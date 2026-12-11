"""Servidor MCP local: traduz PDFs e busca na memória usando a GPU (Ollama).

Ferramentas expostas aos agentes (Claude, ChatGPT, Gemini, Perplexity), todas locais:
  - listar_pdfs(pasta)            lista PDFs do cofre
  - traduzir_pdf(caminho, direcao) gera rascunho de tradução em Traducoes_GPU/
  - traduzir_texto(texto, direcao) traduz um trecho curto
  - buscar_memoria(consulta, n)    busca no índice do Painel IA (porta 8000): PDFs e notas do cofre

Arquitetura única (decisão de 11/12/2026): a busca usa só o índice do Painel IA
(painel_ia/indexar.py). O índice Chroma separado de gpu_memory.py foi descontinuado.

direcao: "en-pt" (inglês → português) ou "pt-en" (português → inglês).

Todo texto traduzido é rascunho de máquina: a revisão final é do Romulo.
Nada é enviado à internet por este servidor.
"""

import re
import subprocess
import time

import requests
from pathlib import Path

from mcp.server.fastmcp import FastMCP

import gpu_memory as gm  # noqa: E402  (põe painel_ia no sys.path)
from pos_traducao import avisos_ingles, corrigir, segmentar, termos_do_glossario  # noqa: E402

ROOT = gm.ROOT
SAIDA_DIR = ROOT / "Traducoes_GPU"
PAINEL_IA_URL = "http://127.0.0.1:8000"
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
    termos = termos_do_glossario(GLOSSARIO)
    if not termos:
        return SYSTEM_BASE
    return SYSTEM_BASE + "\n\nUse obrigatoriamente este glossário:\n" + "\n".join(termos)

mcp = FastMCP("pandora-gpu")


def extrair_texto_pdf(origem: Path) -> str:
    """Texto do PDF pelo pdftotext (Poppler); pypdf só se ele não existir.

    Em 11/12/2026 o pypdf devolveu o Stephens (2000) como códigos de glifo
    ("/C68/C101..."), e o modelo passou 48 min "traduzindo" lixo. O pdftotext leu certo.
    """
    try:
        r = subprocess.run(["pdftotext", "-enc", "UTF-8", str(origem), "-"],
                           capture_output=True, timeout=120)
        texto = r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        texto = ""
    if not texto.strip():
        texto = gm.extrair_texto(origem)
    texto = re.sub(r"\u00ae(?=[a-z])", "fi", texto)  # ligadura "fi" de fontes antigas sai como ®
    texto = re.sub(r"(?m)^\f?\s*Downloaded from .*$\n?", "", texto)  # marca d'água do editor em toda página
    if len(re.findall(r"/C\d+", texto)) > 50:
        raise ValueError("O PDF devolveu códigos de glifo em vez de texto; precisa de OCR antes.")
    return texto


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
    try:
        saida = gm.ask_gpu(f"{DIRECOES[direcao]}\n\nTexto:\n{bloco}", system=montar_system()).strip()
    except requests.RequestException as erro:
        # Um bloco que falha não derruba o artigo inteiro: fica no original, marcado.
        return ("> [!error] Bloco não traduzido (falha do modelo: "
                f"{type(erro).__name__}); mantido no original\n"
                + "\n".join("> " + l for l in bloco.splitlines()))
    # O modelo às vezes repete o rótulo do prompt no início do bloco (visto no teste de 11/12/2026).
    for rotulo in ("Texto:", "Text:", "Tradução:", "Translation:"):
        if saida.startswith(rotulo):
            saida = saida[len(rotulo):].lstrip()
    return corrigir(saida) if direcao == "en-pt" else saida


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

    texto = extrair_texto_pdf(origem).strip()
    if not texto:
        raise ValueError("Sem texto extraível: o PDF parece escaneado. Precisa de OCR antes.")

    inicio = time.perf_counter()
    # Cada lista de referências fica no original, no lugar em que aparece (PDFs com várias cartas).
    saida, n_blocos, traduzidos_txt = [], 0, []
    for tipo, seg in segmentar(texto):
        if tipo == "refs":
            saida.append("> [!quote] Referências mantidas no original (não traduzidas)\n"
                         + "\n".join("> " + l for l in seg.splitlines()))
            continue
        blocos = dividir_blocos(seg)
        n_blocos += len(blocos)
        trad = [_traduzir_bloco(b, direcao) for b in blocos]
        traduzidos_txt += trad
        saida.append("\n\n".join(trad))
    avisos = avisos_ingles("\n".join(traduzidos_txt)) if direcao == "en-pt" else []

    seg_total = time.perf_counter() - inicio
    por_bloco = seg_total / n_blocos if n_blocos else 0
    tempo = (f"Tempo: {int(seg_total // 60)} min {int(seg_total % 60)} s"
             f" ({por_bloco:.0f} s por bloco)")
    SAIDA_DIR.mkdir(exist_ok=True)
    destino = SAIDA_DIR / f"{origem.stem}_{direcao}_RASCUNHO.md"
    cabecalho = (
        f"> [!warning] Rascunho de tradução automática ({gm.LLM_MODEL}, local). "
        "Não revisado. Não citar sem conferir no original.\n"
        f"> Origem: {origem.relative_to(ROOT)} · Blocos traduzidos: {n_blocos}\n"
        f"> {tempo}\n\n"
    )
    partes = [cabecalho + "\n\n".join(saida)]
    if avisos:
        partes.append(
            "## ⚠️ Conferir: possível inglês que sobrou na tradução\n\n"
            + "\n".join(f"- {a}" for a in avisos)
        )
    destino.write_text("\n\n".join(partes) + "\n", encoding="utf-8")
    return f"{destino.relative_to(ROOT)} · {tempo}"


@mcp.tool()
def buscar_memoria(consulta: str, n: int = 5) -> str:
    """Busca os trechos mais parecidos com a consulta no índice do Painel IA (PDFs e notas do cofre)."""
    import requests

    try:
        r = requests.post(f"{PAINEL_IA_URL}/buscar", json={"pergunta": consulta, "top_k": n}, timeout=120)
        r.raise_for_status()
    except requests.RequestException as exc:
        return f"Painel IA desligado ou com erro ({exc}). Ligue com 'Ligar Painel IA.bat'."
    itens = r.json().get("resultados", [])
    if not itens:
        return "Nenhum trecho encontrado."
    return "\n\n".join(
        f"[{i}] {it.get('codigo') or '-'} · {it.get('caminho_relativo')} · p. {it.get('pagina')} "
        f"· {it.get('procedencia', '')}\n{it.get('texto', '')}"
        for i, it in enumerate(itens, 1)
    )


if __name__ == "__main__":
    mcp.run()
