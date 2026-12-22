"""Testes isolados do unificador/deduplicador PRISMA 2020 (sem tocar no cofre real)."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import prisma_dedup as pdp  # noqa: E402


class PrismaDedupTest(unittest.TestCase):
    def test_unifica_e_deduplica_por_doi_e_titulo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pubmed = base / "pubmed.json"
            pubmed.write_text(json.dumps([
                {
                    "pmid": "43078422",
                    "title": "Explainable AI in feline lower urinary tract disease",
                    "authors": ["Silva A", "Costa B"],
                    "year": "2026",
                    "journal": "The Veterinary Journal",
                    "doi": "https://doi.org/10.1016/j.tvjl.2026.106980",
                    "abstract": "Resumo completo do PubMed.",
                },
                {
                    "pmid": "39682445",
                    "title": "Heart rate variability in cats with FLUTD",
                    "authors": ["Pereira C"],
                    "year": "2024",
                    "journal": "Animals",
                    "doi": "10.3390/ani14233479",
                },
            ]), encoding="utf-8")

            scopus = base / "scopus.bib"
            scopus.write_text(
                "@article{silva2026,\n"
                "  title = {Explainable AI in feline lower urinary tract disease},\n"
                "  author = {Silva, A. and Costa, B.},\n"
                "  year = {2026},\n"
                "  journal = {The Veterinary Journal},\n"
                "  doi = {10.1016/j.tvjl.2026.106980}\n"
                "}\n"
                "@article{novo2025,\n"
                "  title = {Smart litter box monitoring for feline stress},\n"
                "  author = {Tanaka, K.},\n"
                "  year = {2025},\n"
                "  journal = {Sensors},\n"
                "  doi = {10.3390/s25010001}\n"
                "}\n",
                encoding="utf-8",
            )

            scielo = base / "scielo.csv"
            scielo.write_text(
                "Title,Authors,Year,Journal,DOI\n"
                "\"Heart rate variability in cats with FLUTD!\",\"Pereira, C.\",2024,Animals,\n"
                "\"Síndrome de Pandora e estresse crônico em gatos\",\"Lima, M.\",2026,CRMV-SP,\n",
                encoding="utf-8",
            )

            saida = base / "saida"
            rc = pdp.main([
                "--saida", str(saida),
                "--pubmed", str(pubmed),
                "--scopus", str(scopus),
                "--scielo", str(scielo),
            ])
            self.assertEqual(rc, 0)

            with (saida / "triagem_prisma.csv").open(encoding="utf-8-sig") as f:
                linhas = list(csv.DictReader(f))
            # 2 PubMed + 2 Scopus + 2 SciELO = 6 brutos; 2 duplicatas (1 por DOI, 1 por título) -> 4 únicos
            self.assertEqual(len(linhas), 4)
            por_doi = {l["doi"]: l for l in linhas if l["doi"]}
            self.assertEqual(por_doi["10.1016/j.tvjl.2026.106980"]["bases"], "PubMed; Scopus")
            self.assertEqual(por_doi["10.1016/j.tvjl.2026.106980"]["resumo"], "Resumo completo do PubMed.")
            self.assertEqual(por_doi["10.3390/ani14233479"]["bases"], "PubMed; SciELO")

            resumo = (saida / "resumo_prisma.md").read_text(encoding="utf-8")
            self.assertIn("**Total identificado** | **6**", resumo)
            self.assertIn("Duplicatas removidas | 2", resumo)
            self.assertIn("**Registros únicos para triagem** | **4**", resumo)


if __name__ == "__main__":
    unittest.main()
