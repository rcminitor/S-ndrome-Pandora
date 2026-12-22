"""Unificador e deduplicador PRISMA 2020 (PubMed JSON, Scopus, Web of Science e SciELO).

Lê exportações brutas (.json, .bib, .csv, .tsv/.txt) sem alterá-las, remove duplicatas
por DOI (canônico) ou título normalizado e gera:
  - triagem_prisma.csv  (UTF-8 com BOM, pronto para Excel)
  - resumo_prisma.md    (contagens auditáveis por base e fluxo PRISMA)

Uso:
  python scripts/prisma_dedup.py --saida <pasta_saida> \
      --pubmed abstracts_broad.json \
      --scopus scopus.bib \
      --wos wos.bib \
      --scielo scielo.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Registro:
    base: str
    titulo: str = ""
    autores: str = ""
    ano: str = ""
    periodico: str = ""
    doi: str = ""
    pmid: str = ""
    resumo: str = ""
    arquivo_origem: str = ""
    bases: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.doi = normalizar_doi(self.doi)
        if not self.bases and self.base:
            self.bases = [self.base]


def normalizar_doi(doi: str) -> str:
    d = (doi or "").strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d, flags=re.I)
    d = re.sub(r"^doi:\s*", "", d, flags=re.I)
    return d.strip().rstrip(".").lower()


def normalizar_titulo(titulo: str) -> str:
    t = unicodedata.normalize("NFD", (titulo or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def _extrair_ano(valor: str) -> str:
    m = re.search(r"\b(19|20)\d{2}\b", str(valor or ""))
    return m.group(0) if m else ""


def _limpar_bibtex(valor: str) -> str:
    v = (valor or "").strip().strip(",").strip()
    if (v.startswith("{") and v.endswith("}")) or (v.startswith('"') and v.endswith('"')):
        v = v[1:-1]
    v = re.sub(r"[{}]", "", v)
    return " ".join(v.split())


def ler_bibtex(caminho: Path, base: str) -> list[Registro]:
    texto = caminho.read_text(encoding="utf-8-sig", errors="replace")
    entradas = re.split(r"(?m)^@\w+\s*\{", texto)[1:]
    registros: list[Registro] = []
    for bloco in entradas:
        campos: dict[str, str] = {}
        for m in re.finditer(
            r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)",
            bloco,
            re.M | re.S,
        ):
            campos[m.group(1).lower()] = _limpar_bibtex(m.group(2))
        if not campos.get("title") and not campos.get("doi"):
            continue
        registros.append(
            Registro(
                base=base,
                titulo=campos.get("title", ""),
                autores=campos.get("author", ""),
                ano=_extrair_ano(campos.get("year", "")),
                periodico=campos.get("journal", "") or campos.get("booktitle", ""),
                doi=campos.get("doi", ""),
                pmid=campos.get("pmid", ""),
                resumo=campos.get("abstract", ""),
                arquivo_origem=caminho.name,
            )
        )
    return registros


def ler_csv_ou_tsv(caminho: Path, base: str) -> list[Registro]:
    texto = caminho.read_text(encoding="utf-8-sig", errors="replace")
    amostra = texto[:4096]
    delimitador = "\t" if amostra.count("\t") > amostra.count(",") else ","
    leitor = csv.DictReader(texto.splitlines(), delimiter=delimitador)
    registros: list[Registro] = []

    def pegar(row: dict[str, str], *chaves: str) -> str:
        mapa = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        for c in chaves:
            if mapa.get(c):
                return mapa[c]
        return ""

    for row in leitor:
        titulo = pegar(row, "title", "ti", "título", "document title", "article title")
        doi = pegar(row, "doi", "di")
        if not titulo and not doi:
            continue
        registros.append(
            Registro(
                base=base,
                titulo=titulo,
                autores=pegar(row, "authors", "author", "au", "af", "autores"),
                ano=_extrair_ano(pegar(row, "year", "py", "ano", "publication year")),
                periodico=pegar(row, "source title", "so", "journal", "periodico", "periódico", "publication name"),
                doi=doi,
                pmid=pegar(row, "pubmed id", "pmid", "pm"),
                resumo=pegar(row, "abstract", "ab", "resumo"),
                arquivo_origem=caminho.name,
            )
        )
    return registros


def ler_pubmed_json(caminho: Path, base: str = "PubMed") -> list[Registro]:
    dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    itens = dados if isinstance(dados, list) else dados.get("articles") or dados.get("records") or list(dados.values())
    registros: list[Registro] = []
    for item in itens:
        if not isinstance(item, dict):
            continue
        autores = item.get("authors") or item.get("author") or ""
        if isinstance(autores, list):
            autores = "; ".join(str(a) for a in autores)
        registros.append(
            Registro(
                base=base,
                titulo=str(item.get("title") or item.get("titulo") or "").strip(),
                autores=str(autores).strip(),
                ano=_extrair_ano(item.get("year") or item.get("pubdate") or item.get("ano") or ""),
                periodico=str(item.get("journal") or item.get("source") or item.get("periodico") or "").strip(),
                doi=str(item.get("doi") or "").strip(),
                pmid=str(item.get("pmid") or item.get("uid") or "").strip(),
                resumo=str(item.get("abstract") or item.get("resumo") or "").strip(),
                arquivo_origem=caminho.name,
            )
        )
    return registros


def ler_arquivo(caminho: Path, base: str) -> list[Registro]:
    ext = caminho.suffix.lower()
    if ext == ".json":
        return ler_pubmed_json(caminho, base)
    if ext == ".bib":
        return ler_bibtex(caminho, base)
    if ext in (".csv", ".tsv", ".txt"):
        return ler_csv_ou_tsv(caminho, base)
    raise ValueError(f"Formato não suportado: {caminho.name} (use .json, .bib, .csv, .tsv ou .txt)")


def _qualidade(r: Registro) -> tuple[int, int, int, int]:
    return (1 if r.doi else 0, 1 if r.resumo else 0, 1 if r.pmid else 0, len(r.autores))


def deduplicar(registros: list[Registro]) -> tuple[list[Registro], list[dict]]:
    """Remove duplicatas por DOI exato (prioritário) ou título normalizado.

    Mantém a versão mais completa (com DOI e resumo) e registra todas as bases de origem.
    """
    por_doi: dict[str, int] = {}
    por_titulo: dict[str, int] = {}
    unicos: list[Registro] = []
    duplicatas: list[dict] = []

    for r in registros:
        idx: int | None = None
        motivo = ""
        t_norm = normalizar_titulo(r.titulo)
        if r.doi and r.doi in por_doi:
            idx = por_doi[r.doi]
            motivo = "DOI"
        elif t_norm and t_norm in por_titulo:
            idx = por_titulo[t_norm]
            motivo = "título"

        if idx is None:
            novo_idx = len(unicos)
            copia = Registro(
                base=r.base, titulo=r.titulo, autores=r.autores, ano=r.ano,
                periodico=r.periodico, doi=r.doi, pmid=r.pmid, resumo=r.resumo,
                arquivo_origem=r.arquivo_origem, bases=[r.base],
            )
            unicos.append(copia)
            if copia.doi:
                por_doi[copia.doi] = novo_idx
            if t_norm:
                por_titulo[t_norm] = novo_idx
        else:
            alvo = unicos[idx]
            if r.base not in alvo.bases:
                alvo.bases.append(r.base)
            duplicatas.append({
                "motivo": motivo,
                "base_duplicada": r.base,
                "base_canonica": alvo.bases[0],
                "doi": r.doi or alvo.doi,
                "titulo": r.titulo or alvo.titulo,
            })
            if _qualidade(r) > _qualidade(alvo):
                bases_atuais = list(alvo.bases)
                unicos[idx] = Registro(
                    base=bases_atuais[0], titulo=r.titulo or alvo.titulo,
                    autores=r.autores or alvo.autores, ano=r.ano or alvo.ano,
                    periodico=r.periodico or alvo.periodico, doi=r.doi or alvo.doi,
                    pmid=r.pmid or alvo.pmid, resumo=r.resumo or alvo.resumo,
                    arquivo_origem=r.arquivo_origem or alvo.arquivo_origem,
                    bases=bases_atuais,
                )
            else:
                if not alvo.doi and r.doi:
                    alvo.doi = r.doi
                if not alvo.pmid and r.pmid:
                    alvo.pmid = r.pmid
                if not alvo.resumo and r.resumo:
                    alvo.resumo = r.resumo
            if unicos[idx].doi:
                por_doi[unicos[idx].doi] = idx
            if t_norm:
                por_titulo[t_norm] = idx

    return unicos, duplicatas


def gerar_saidas(por_base: dict[str, list[Registro]], saida_dir: Path) -> dict:
    saida_dir.mkdir(parents=True, exist_ok=True)
    todos = [r for lista in por_base.values() for r in lista]
    unicos, duplicatas = deduplicar(todos)

    csv_path = saida_dir / "triagem_prisma.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id_triagem", "bases", "ano", "titulo", "autores", "periodico",
                    "doi", "pmid", "decisao", "motivo_exclusao", "notas", "resumo"])
        for i, r in enumerate(unicos, 1):
            w.writerow([f"RS{i:03d}", "; ".join(r.bases), r.ano, r.titulo, r.autores,
                        r.periodico, r.doi, r.pmid, "", "", "", r.resumo])

    md_path = saida_dir / "resumo_prisma.md"
    linhas = [
        "# Resumo da deduplicação — PRISMA 2020",
        "",
        f"Gerado em: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        "## Identificação por base",
        "",
        "| Base | Registros brutos |",
        "| --- | ---: |",
    ]
    for base, lista in por_base.items():
        linhas.append(f"| {base} | {len(lista)} |")
    linhas += [
        f"| **Total identificado** | **{len(todos)}** |",
        f"| Duplicatas removidas | {len(duplicatas)} |",
        f"| **Registros únicos para triagem** | **{len(unicos)}** |",
        "",
        f"Planilha gerada: `{csv_path.name}`.",
    ]
    md_path.write_text("\n".join(linhas) + "\n", encoding="utf-8")

    return {
        "total_identificado": len(todos),
        "duplicatas_removidas": len(duplicatas),
        "unicos": len(unicos),
        "csv": str(csv_path),
        "md": str(md_path),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Unifica e deduplica exportações PRISMA 2020.")
    ap.add_argument("--saida", required=True, help="Pasta para salvar triagem_prisma.csv e resumo_prisma.md")
    ap.add_argument("--pubmed", nargs="*", default=[], help="Exportações do PubMed (.json/.bib/.csv)")
    ap.add_argument("--scopus", nargs="*", default=[], help="Exportações da Scopus (.bib/.csv)")
    ap.add_argument("--wos", nargs="*", default=[], help="Exportações da Web of Science (.bib/.txt/.csv)")
    ap.add_argument("--scielo", nargs="*", default=[], help="Exportações da SciELO (.bib/.csv)")
    args = ap.parse_args(argv)

    por_base: dict[str, list[Registro]] = {}
    for nome, arquivos in (("PubMed", args.pubmed), ("Scopus", args.scopus),
                           ("Web of Science", args.wos), ("SciELO", args.scielo)):
        if not arquivos:
            continue
        lista: list[Registro] = []
        for arq in arquivos:
            lista.extend(ler_arquivo(Path(arq), nome))
        por_base[nome] = lista

    if not por_base:
        ap.error("Informe ao menos uma exportação (--pubmed, --scopus, --wos ou --scielo).")

    res = gerar_saidas(por_base, Path(args.saida))
    print(f"Identificados: {res['total_identificado']} | Duplicatas: {res['duplicatas_removidas']} | Únicos: {res['unicos']}")
    print(f"CSV: {res['csv']}")
    print(f"Resumo: {res['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
