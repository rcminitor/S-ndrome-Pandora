"""Servidor MCP local: tradução e busca na memória usando a GPU (Ollama).

Ferramentas expostas aos agentes (Claude, ChatGPT, Gemini, Perplexity), todas locais:
  - listar_pdfs(pasta)          lista PDFs do cofre
  - traduzir_texto(texto)       traduz um trecho do inglês para o português
  - buscar_memoria(consulta, n) busca no índice do Painel IA (porta 8000): PDFs e notas do cofre

Arquitetura única: a busca usa só o índice do Painel IA (painel_ia/indexar.py) e a tradução usa
só o motor de painel_ia/traduzir_artigo.py, pelo cache_traducao.py (o mesmo do "Traduzir PT" do
painel). Artigos inteiros: a tarefa diária "Pandora - traducao diaria (10 artigos)".

Todo texto traduzido é rascunho de máquina: a revisão final é do Romulo.
Nada é enviado à internet por este servidor.
"""

from mcp.server.fastmcp import FastMCP

import gpu_memory as gm  # noqa: E402  (põe painel_ia no sys.path)

ROOT = gm.ROOT
PAINEL_IA_URL = "http://127.0.0.1:8000"

mcp = FastMCP("pandora-gpu")


def _resolver_caminho(caminho: str):
    """Aceita só arquivos dentro do cofre (impede sair da pasta)."""
    alvo = (ROOT / caminho).resolve()
    if ROOT.resolve() not in alvo.parents and alvo != ROOT.resolve():
        raise ValueError("Caminho fora do cofre não é permitido.")
    return alvo


@mcp.tool()
def listar_pdfs(pasta: str = "PDF") -> list[str]:
    """Lista os PDFs dentro de uma pasta do cofre (caminhos relativos à raiz)."""
    base = _resolver_caminho(pasta)
    if not base.is_dir():
        raise ValueError(f"Pasta não encontrada: {pasta}")
    return sorted(str(p.relative_to(ROOT)) for p in base.rglob("*.pdf"))[:300]


@mcp.tool()
def traduzir_texto(texto: str) -> str:
    """Traduz um trecho do inglês para o português (motor único do projeto, com cache e checagem).

    Resultado é rascunho não revisado; os alertas da checagem vêm no fim."""
    import cache_traducao

    trad, alertas, _ = cache_traducao.traduzir(texto)
    if alertas:
        trad += "\n\n> [!warning] Conferir:\n" + "\n".join(f"> - {a}" for a in alertas)
    return trad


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
