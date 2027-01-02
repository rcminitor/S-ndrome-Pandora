"""Deixa o site leve para abrir no celular. Roda só na publicação, na cópia que vai para o GitHub Pages.

Os textos dos fichamentos e da leitura comentada são 5 dos 7 MB da página e quase nunca são lidos na
abertura. Aqui a página passa a carregar `dados_leves.js`, que tem as listas sem os textos, e o navegador
baixa o arquivo completo quando a pessoa abre um deles (`pandoraBaixarTextos`, no app.js).

O `?v=` de cada script e estilo passa a ser calculado do conteúdo: o que mudou aparece ao recarregar, sem
ninguém precisar trocar a versão à mão.

No repositório nada muda, e o site aberto direto do disco continua carregando tudo. Se a página não estiver
como o esperado, ela é publicada como está: mais pesada, mas no ar.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from verificar_site_publicado import extrair_js

LEVE = "dados_leves.js"


def _ficha_leve(ficha: dict) -> dict:
    return {k: v for k, v in ficha.items() if k != "md"}


def _comentada_leve(item: dict) -> dict:
    # A barra do topo do Estudo (estudo_foco.js) mostra o resumo e o primeiro uso, sem o exemplo; dos outros, só as páginas.
    usos = item.get("onde_usar") or []
    primeiro = [{k: v for k, v in u.items() if k != "exemplo"} for u in usos[:1]]
    outras = sorted({p for u in usos[1:] for p in u.get("paginas_pdf") or []})
    return {"codigo": item["codigo"], "relevancia": item.get("relevancia"),
            "vale_ler": item.get("vale_ler"), "paginas_pdf": item.get("paginas_pdf"),
            "impressao": item.get("impressao"), "onde_usar": primeiro + ([{"paginas_pdf": outras}] if outras else []),
            "pontos": sum(1 for p in item.get("pontos_principais") or [] if p.get("pagina_pdf"))}


# arquivo completo: (variável, lista dentro dela, o que a abertura da página precisa de cada item)
PESADOS = {
    "dados_fichamentos.js": ("DADOS_FICHAMENTOS", "fichamentos", _ficha_leve),
    "dados_leitura_comentada.js": ("DADOS_LEITURA_COMENTADA", "itens", _comentada_leve),
}


def _versao(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()[:10]


def aliviar(raiz: Path) -> bool:
    """Troca os arquivos pesados pela lista leve. Devolve False, sem mudar nada, se já estiver trocado."""
    raiz = Path(raiz)
    index = raiz / "index.html"
    html = index.read_text(encoding="utf-8")
    if f'src="{LEVE}' in html:
        return False
    leves = "// Gerado na publicação por painel_local/aliviar_site.py: as listas, sem os textos.\n"
    for i, (nome, (variavel, lista, leve)) in enumerate(PESADOS.items()):
        bruto = (raiz / nome).read_bytes()
        dados = extrair_js(bruto.decode("utf-8-sig"), variavel)
        dados = {**dados, lista: [leve(item) for item in dados[lista]], "textos": f"{nome}?v={_versao(bruto)}"}
        leves += f"window.{variavel} = {json.dumps(dados, ensure_ascii=False, separators=(',', ':'))};\n"
        novo = f'<script src="{LEVE}"></script>' if i == 0 else ""      # entra no lugar do primeiro
        html, n = re.subn(rf'<script\s+src="{re.escape(nome)}(?:\?v=[^"]*)?"\s*></script>', novo, html)
        if n != 1:
            raise ValueError(f"esperava uma vez o {nome} no index.html e achei {n}")

    def com_versao(m: re.Match) -> str:
        arquivo = m.group(2)
        conteudo = leves.encode("utf-8") if arquivo == LEVE else (raiz / arquivo).read_bytes()
        return f'{m.group(1)}{arquivo}?v={_versao(conteudo)}"'

    html = re.sub(r'(<(?:script src|link rel="stylesheet" href)=")(?!https?:)([^"?]+)(?:\?v=[^"]*)?"', com_versao, html)
    (raiz / LEVE).write_text(leves, encoding="utf-8", newline="\n")
    index.write_text(html, encoding="utf-8", newline="\n")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Alivia a abertura do site na cópia que será publicada")
    parser.add_argument("raiz", type=Path, help="pasta que será publicada (o index.html dela é alterado)")
    raiz = parser.parse_args(argv).raiz
    try:
        mudou = aliviar(raiz)
    except (OSError, ValueError, KeyError, TypeError) as erro:
        print(f"::warning::O site vai ao ar sem o alívio de peso: {type(erro).__name__}: {erro}")
        return 0
    print("Abertura do site aliviada." if mudou else "O site já estava aliviado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
