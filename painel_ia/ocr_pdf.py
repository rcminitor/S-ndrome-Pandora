"""OCR de PDFs com camada de texto ilegível ou ausente, no processador (RapidOCR/onnxruntime).

Não usa a placa de vídeo. Mesmo assim, rode com o Ollama parado: é pesado para o processador e a memória.
Grava o texto ao lado do PDF, em <nome>.ocr.txt, que o fichar_rascunho.py usa no lugar
da camada de texto do PDF. Os PDFs e o .ocr.txt ficam no cofre (PDF\\ está fora do Git).

Uso: python painel_ia/ocr_pdf.py <pdf ou pasta> [...] [--refazer]
Cerca de 20 s por página. Fórmulas não saem confiáveis: confira no PDF.
"""
import argparse
import sys
import time
from pathlib import Path

import pymupdf

DPI = 250  # abaixo disso o OCR erra letras pequenas; acima, só fica mais lento
REPO = Path(__file__).resolve().parent.parent


def ler_imagens_das_paginas(pdf: Path, paginas: set[int]) -> dict[int, str]:
    """Lê imagens visíveis das páginas indicadas (base 1), sem gravar no cofre."""
    from rapidocr_onnxruntime import RapidOCR

    motor = None
    textos = {}
    with pymupdf.open(pdf) as doc:
        for numero in sorted(paginas):
            if not 1 <= numero <= len(doc):
                continue
            pagina = doc[numero - 1]
            linhas = []
            for imagem in pagina.get_image_info():
                area = (pymupdf.Rect(imagem["bbox"]) * pagina.rotation_matrix) & pagina.rect
                if area.is_empty:
                    continue
                if motor is None:
                    motor = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
                pixels = pagina.get_pixmap(dpi=DPI, clip=area)
                resultado, _ = motor(pixels.tobytes("png"))
                linhas.extend(texto for _, texto, confianca in resultado or [] if confianca >= 0.90)
            if linhas:
                textos[numero] = "\n".join(linhas)
    return textos


def ocr_pdf(pdf: Path, motor) -> str:
    partes = []
    with pymupdf.open(pdf) as doc:
        for i, pag in enumerate(doc, 1):
            t0 = time.time()
            res, _ = motor(pag.get_pixmap(dpi=DPI).tobytes("png"))
            # ordena as caixas por linha (faixas de 12 px) e, dentro da linha, da esquerda para a direita
            linhas = [r[1] for r in sorted(res or [], key=lambda r: (round(r[0][0][1] / 12), r[0][0][0]))]
            partes.append(f"\n--- página {i} ---\n" + "\n".join(linhas))
            print(f"  p.{i}: {len(linhas)} linhas, {time.time() - t0:.0f} s", flush=True)
    return "".join(partes) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("caminhos", nargs="+", type=Path, help="PDFs ou pastas com PDFs")
    ap.add_argument("--refazer", action="store_true", help="refaz mesmo se o .ocr.txt já existir")
    a = ap.parse_args()

    pdfs = []
    for c in a.caminhos:
        pdfs += sorted(c.glob("*.pdf")) if c.is_dir() else [c]
    if any(REPO in p.resolve().parents for p in pdfs):
        sys.exit("Os PDFs ficam no cofre, não no repositório do painel (que é público).")

    from rapidocr_onnxruntime import RapidOCR  # import lento: só depois de validar os argumentos
    motor = RapidOCR()
    for pdf in pdfs:
        destino = pdf.with_suffix(".ocr.txt")
        if destino.exists() and not a.refazer:
            print(f"pulado (já existe): {destino.name}")
            continue
        print(f"OCR {pdf.name}")
        t0 = time.time()
        destino.write_text(ocr_pdf(pdf, motor), encoding="utf-8")
        print(f"ok {destino.name}: {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
