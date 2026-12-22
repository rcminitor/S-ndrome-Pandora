"""
Contagens das leituras — trechos relevantes e referências citadas de cada PDF do acervo
======================================================================================

Preenche as colunas "Trechos relevantes" e "Citações" do Registro de leituras para os
artigos que os agentes leram fora do painel. Usa as mesmas funções do leitor_artigos.py
(extração, palavras-chave da tese e ligação citação → referência), mas:

  • sem IA (0 token) e sem internet: nada é baixado, por isso "Baixados" continua "—";
  • sem a triagem da IA: "trechos relevantes" são os parágrafos com termos da tese;
  • o que não foi reconhecido no PDF fica vazio, com o motivo. Nunca vira zero.

Grava só números em Leitura\\Contagens das leituras.json do cofre (nenhum texto de artigo).
Não altera a marcação de leitura do Romulo nem as contagens feitas pelo painel.

Uso (na pasta do projeto):
    python painel_local/contar_leituras.py              conta e atualiza dados_leituras.js
    python painel_local/contar_leituras.py --publicar   também faz commit e push dos dados
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
for _p in (RAIZ / "agentes_crewai", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

ARQUIVO = Path("Leitura") / "Contagens das leituras.json"
VERSAO = 1
CAMPOS = ("paragrafos", "relevantes", "referencias", "citadas")


def resumir(trechos: list, refs: list) -> dict:
    """Números de um PDF já extraído. None = não reconhecido (o motivo vai em avisos)."""
    if not trechos:
        return {**dict.fromkeys(CAMPOS), "avisos": ["PDF sem camada de texto"]}
    citadas = sum(1 for r in refs if r.citada_em)
    avisos = []
    if not refs:
        avisos.append("lista de referências não reconhecida")
    elif not citadas:
        avisos.append("citações no texto não reconhecidas")
    return {"paragrafos": len(trechos), "relevantes": sum(1 for t in trechos if t.pontos > 0),
            "referencias": len(refs) or None, "citadas": citadas or None, "avisos": avisos}


def contar_pdf(pdf: Path) -> dict:
    import leitor_artigos as la
    trechos, bruto = la.extrair(pdf)
    refs = la.separar_referencias(bruto)
    la.ligar_citacoes(trechos, refs)
    la.pontuar(trechos)
    return resumir(trechos, refs)


def carregar(cofre_dir: Path) -> dict[str, dict]:
    arq = Path(cofre_dir) / ARQUIVO
    if not arq.exists():
        return {}
    dados = json.loads(arq.read_text(encoding="utf-8"))
    if dados.get("schema_version") != VERSAO:
        raise ValueError("Versão desconhecida das contagens das leituras")
    return dados.get("artigos", {})


def _gravar(cofre_dir: Path, artigos: dict) -> None:
    arq = Path(cofre_dir) / ARQUIVO
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema_version": VERSAO, "artigos": artigos}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(arq)


def contar_acervo(itens: list[dict], cofre_dir: Path, contar=contar_pdf, parar=lambda: False) -> tuple[dict, list[str]]:
    """Conta os PDFs ativos. PDF igual ao da última contagem (sha256) não é relido."""
    artigos, erros = carregar(cofre_dir), []
    for i, item in enumerate(itens, 1):
        if parar():
            erros.append("parada pedida em PARAR_TODOS")
            break
        codigo = str(item["codigo"]).strip()
        pdf = Path(cofre_dir) / str(item["arquivo"]).replace("\\", "/")
        try:
            sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
            if artigos.get(codigo, {}).get("pdf_sha256") == sha:
                continue
            artigos.pop(codigo, None)                      # o PDF mudou: a contagem antiga não vale mais
            artigos[codigo] = {"data": datetime.now().date().isoformat(), "pdf_sha256": sha, **contar(pdf)}
        except Exception as e:
            erros.append(f"{codigo}: {type(e).__name__}: {e}")
            continue
        r = artigos[codigo]
        print(f"[{i}/{len(itens)}] #{codigo}: {r['relevantes']} trechos, {r['citadas']} citadas de "
              f"{r['referencias']} referências" + (" · " + "; ".join(r["avisos"]) if r["avisos"] else ""))
        _gravar(cofre_dir, artigos)                        # salva a cada artigo: parar no meio não perde nada
    _gravar(cofre_dir, artigos)
    return artigos, erros


def integrar_contagens(saida: list[dict], cofre_dir: Path) -> list[str]:
    """Completa as linhas sem contagem do painel; as do painel ficam como estão."""
    try:
        artigos = carregar(cofre_dir)
    except (OSError, ValueError) as e:
        return [f"contagens das leituras ignoradas: {e}"]
    for linha in saida:
        c = artigos.get(str(linha.get("codigo", "")))
        if not c or linha.get("relevantes") is not None:
            continue
        linha.update(relevantes=c.get("relevantes"), referencias=c.get("referencias"), citadas=c.get("citadas"),
                     contagem_automatica=True, contagem_data=c.get("data", ""), contagem_avisos=c.get("avisos", []))
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description="Conta trechos relevantes e referências citadas do acervo (sem IA)")
    ap.add_argument("--publicar", action="store_true", help="commit e push de dados_leituras.js")
    a = ap.parse_args()

    marcador = RAIZ / "_local" / "continuidade" / "PARAR_TODOS"
    if marcador.exists():
        print("Parada global ativa (PARAR_TODOS). Nada foi lido.")
        return 1
    import contexto_cofre
    import leitor_artigos  # noqa: F401  (falta de dependência aparece aqui, não em cada PDF)
    from acervo_ativo import itens_ativos
    from cofre import Cofre
    from registro import SITE, Registro
    base = contexto_cofre.raiz()
    if not base:
        print("Cofre não encontrado. Rode no PC onde ele fica.")
        return 1
    os.environ["COFRE_DIR"] = str(base)
    itens = itens_ativos(RAIZ, base)
    artigos, erros = contar_acervo(itens, base, parar=marcador.exists)
    vazios = [c for c, r in artigos.items() if r.get("citadas") is None]
    print(f"\n{len(artigos)} de {len(itens)} artigos contados; {len(vazios)} sem citações reconhecidas"
          + (f" ({', '.join(vazios)})" if vazios else ""))
    for e in erros:
        print("AVISO:", e)
    if marcador.exists():
        return 1

    biblioteca = Path(leitor_artigos.CFG.get("BIBLIOTECA") or base / "Leitura")
    reg = Registro(biblioteca, RAIZ, publicar=False, cofre=Cofre(base, biblioteca))
    if not a.publicar:
        reg.escrever_site()
        print("dados_leituras.js atualizado (sem commit).")
        return 1 if erros else 0
    reg._publicar("contagem de trechos e citações")
    print("Publicado no site." if SITE["ok"] else f"Não publicou: {SITE['erro']}")
    return 0 if SITE["ok"] and not erros else 1


if __name__ == "__main__":
    sys.exit(main())
