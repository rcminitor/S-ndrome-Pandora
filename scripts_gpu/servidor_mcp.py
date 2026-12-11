"""Servidor MCP local: traduz PDFs e busca na memória usando a GPU (Ollama).

Ferramentas expostas aos agentes (Claude, ChatGPT, Gemini, Perplexity), todas locais:
  - listar_pdfs(pasta)            lista PDFs do cofre
  - traduzir_pdf(caminho, direcao) gera rascunho de tradução em Traducoes_GPU/
  - traduzir_texto(texto, direcao) traduz um trecho curto
  - buscar_memoria(consulta, n)    busca trechos em 00_Memoria_IA e Fontes

direcao: "en-pt" (inglês → português) ou "pt-en" (português → inglês).

Todo texto traduzido é rascunho de máquina: a revisão final é do Romulo.
Nada é enviado à internet por este servidor.
"""

from pathlib import Path

from mcp.server.fastmcp import FastMCP

import gpu_memory as gm

ROOT = gm.ROOT
SAIDA_DIR = ROOT / "Traducoes_GPU"
LIMITE_BLOCO = 3000  # caracteres por bloco enviado ao modelo

DIRECOES = {
    "en-pt": "Traduza o texto do inglês para o português acadêmico brasileiro.",
    "pt-en": "Translate the text from Portuguese to academic English.",
}

GLOSSARIO = Path(__file__).resolve().parent / "glossario_traducao.txt"

SYSTEM_BASE = (
    "Você é um tradutor técnico-acadêmico. Traduza fielmente, sem resumir, sem "
    "acrescentar informação e sem corrigir dados. Mantenha intactos números, "
    "unidades, siglas, nomes próprios, DOIs, URLs e citações no formato (Autor, ano). "
    "Devolva apenas a tradução, sem comentários."
)


def montar_system() -> str:
    """Prompt do tradutor + glossário editável (um termo por linha: origem = destino)."""
    if not GLOSSARIO.exists():
        return SYSTEM_BASE
    termos = [
        linha.strip()
        for linha in GLOSSARIO.read_text(encoding="utf-8").splitlines()
        if linha.strip() and not linha.lstrip().startswith("#")
    ]
    if not termos:
        return SYSTEM_BASE
    return SYSTEM_BASE + "\n\nUse obrigatoriamente este glossário:\n" + "\n".join(termos)

mcp = FastMCP("pandora-gpu")


def _resolver_caminho(caminho: str) -> Path:
    """Aceita só arquivos dentro do cofre (impede sair da pasta)."""
    alvo = (ROOT / caminho).resolve()
    if ROOT.resolve() not in alvo.parents and alvo != ROOT.resolve():
        raise ValueError("Caminho fora do cofre não é permitido.")
    return alvo


def _validar_direcao(direcao: str) -> str:
    if direcao not in DIRECOES:
        raise ValueError("direcao deve ser 'en-pt' ou 'pt-en'.")
    return direcao


def dividir_blocos(texto: str, limite: int = LIMITE_BLOCO) -> list[str]:
    """Divide em blocos sem sobreposição, respeitando parágrafos quando possível."""
    blocos, atual = [], ""
    for paragrafo in (p.strip() for p in texto.split("\n\n")):
        if not paragrafo:
            continue
        while len(paragrafo) > limite:  # parágrafo gigante: corta no espaço mais próximo
            corte = paragrafo.rfind(" ", 0, limite)
            corte = corte if corte > 0 else limite
            if atual:
                blocos.append(atual)
                atual = ""
            blocos.append(paragrafo[:corte].strip())
            paragrafo = paragrafo[corte:].strip()
        if len(atual) + len(paragrafo) + 2 > limite and atual:
            blocos.append(atual)
            atual = paragrafo
        else:
            atual = f"{atual}\n\n{paragrafo}" if atual else paragrafo
    if atual:
        blocos.append(atual)
    return blocos


def _traduzir_bloco(bloco: str, direcao: str) -> str:
    return gm.ask_gpu(f"{DIRECOES[direcao]}\n\nTexto:\n{bloco}", system=montar_system())


@mcp.tool()
def listar_pdfs(pasta: str = "PDF") -> list[str]:
    """Lista os PDFs dentro de uma pasta do cofre (caminhos relativos à raiz)."""
    base = _resolver_caminho(pasta)
    if not base.is_dir():
        raise ValueError(f"Pasta não encontrada: {pasta}")
    return sorted(str(p.relative_to(ROOT)) for p in base.rglob("*.pdf"))[:300]


@mcp.tool()
def traduzir_texto(texto: str, direcao: str) -> str:
    """Traduz um trecho curto. direcao: 'en-pt' ou 'pt-en'. Resultado é rascunho não revisado."""
    _validar_direcao(direcao)
    partes = [_traduzir_bloco(b, direcao) for b in dividir_blocos(texto)]
    return "\n\n".join(partes)


@mcp.tool()
def traduzir_pdf(caminho: str, direcao: str) -> str:
    """Traduz um PDF do cofre em blocos e salva em Traducoes_GPU/. Devolve o caminho do rascunho.

    direcao: 'en-pt' ou 'pt-en'. Precisa de camada de texto (PDF escaneado não é lido).
    """
    _validar_direcao(direcao)
    origem = _resolver_caminho(caminho)
    if origem.suffix.lower() != ".pdf" or not origem.is_file():
        raise ValueError("Informe um arquivo .pdf existente do cofre.")

    texto = gm.extrair_texto(origem).strip()
    if not texto:
        raise ValueError("Sem texto extraível: o PDF parece escaneado. Precisa de OCR antes.")

    blocos = dividir_blocos(texto)
    traduzidos = [_traduzir_bloco(b, direcao) for b in blocos]

    SAIDA_DIR.mkdir(exist_ok=True)
    destino = SAIDA_DIR / f"{origem.stem}_{direcao}_RASCUNHO.md"
    cabecalho = (
        f"> [!warning] Rascunho de tradução automática ({gm.LLM_MODEL}, local). "
        "Não revisado. Não citar sem conferir no original.\n"
        f"> Origem: {origem.relative_to(ROOT)} · Blocos: {len(blocos)}\n\n"
    )
    destino.write_text(cabecalho + "\n\n".join(traduzidos) + "\n", encoding="utf-8")
    return str(destino.relative_to(ROOT))


@mcp.tool()
def buscar_memoria(consulta: str, n: int = 5) -> str:
    """Busca os trechos mais parecidos com a consulta na memória indexada (00_Memoria_IA e Fontes)."""
    col = gm.get_collection()
    res = col.query(query_embeddings=[gm.get_embedding(consulta)], n_results=n)
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    if not docs:
        return "Nenhum trecho encontrado. Rode 'indexar' primeiro."
    return "\n\n".join(
        f"[{i}] {meta['source']}\n{doc}" for i, (doc, meta) in enumerate(zip(docs, metas), 1)
    )


if __name__ == "__main__":
    mcp.run()
