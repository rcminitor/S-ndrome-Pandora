#!/usr/bin/env python
"""Conferência antes do commit: Guardião do acervo e todos os testes, em partes paralelas.

Usa o pytest, como o GitHub: o `unittest discover` deixava de fora os testes escritos como função.
Os arquivos de tests/ são divididos em grupos, um processo por grupo. O que falhou aparece no fim
da saída, porque o vigia e o Painel de Estudo guardam só o final.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PARTES = min(4, os.cpu_count() or 1)      # metade dos núcleos: os painéis e o Ollama seguem em uso
# Os mais demorados, um para cada grupo; os outros são distribuídos em rodízio.
DEMORADOS = ("test_trava_sessao.py", "test_publicar_acervo.py", "test_adaptadores_agentes.py",
             "test_tutor_evidencias.py")


def rodar(*args: str) -> tuple[int, str]:
    r = subprocess.run([sys.executable, *args], cwd=RAIZ, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8",
                            # só o pytest, como no GitHub; as extensões deste PC custam 5 s por processo
                            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, r.stdout + r.stderr


def grupos() -> list[list[str]]:
    nomes = sorted((a.name for a in (RAIZ / "tests").glob("test_*.py")),
                   key=lambda n: (n not in DEMORADOS, n))
    return [g for i in range(PARTES) if (g := nomes[i::PARTES])]


def testar(grupo: list[str]) -> tuple[int, str]:
    return rodar("-m", "pytest", "-q", "-p", "no:cacheprovider", *(f"tests/{nome}" for nome in grupo))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    inicio = time.time()
    codigo, saida = rodar("painel_local/guardiao_acervo.py", "--raiz", ".")
    if codigo:
        print(saida.strip())
        print("[acervo] COMMIT RECUSADO pelo Guardião do acervo.")
        return 1
    with ThreadPoolExecutor(PARTES) as ex:
        resultados = list(ex.map(testar, grupos()))
    aprovados = sum(int(n) for _, s in resultados for n in re.findall(r"(\d+) passed", s))
    falhas = [s.strip() for codigo, s in resultados if codigo]
    if falhas or not aprovados:
        print("\n\n".join(s[-3000:] for s in falhas))
        print("\n[acervo] COMMIT RECUSADO pelos testes:")
        for s in falhas:
            linhas = re.findall(r"(?m)^(?:FAILED|ERROR) .*", s) or [s[-300:]]
            print("\n".join(linha[:220] for linha in linhas[:5]))
        return 1
    print(f"[acervo] Guardião e {aprovados} testes aprovados em {time.time() - inicio:.0f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
