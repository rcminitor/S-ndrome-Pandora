"""Fixture: nenhum agente, rede ou acervo. Arquivos apenas na pasta temporária recebida."""
import os
from pathlib import Path
import subprocess
import sys
import time

pasta = Path(sys.argv[1])
modo = sys.argv[2]
if modo == "supervisor":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from adaptadores_agentes import Plano, executar_processo
    plano = Plano("supervisor_ficticio", (sys.executable, __file__, str(pasta), "arvore"),
                  pasta, "fixture sem rede", "ficticio")
    executar_processo(plano, pasta / "logs", pasta / "controle", timeout=90)
elif modo == "filho":
    (pasta / "filho.pid").write_text(str(os.getpid()))
    while True:
        time.sleep(0.1)
elif modo in ("arvore", "pai_sai"):
    subprocess.Popen([sys.executable, __file__, str(pasta), "filho"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while not (pasta / "filho.pid").exists():
        time.sleep(0.01)
    (pasta / "pronto").write_text(str(os.getpid()))
    if modo == "pai_sai":
        sys.exit(0)
    while True:
        time.sleep(0.1)
elif modo == "saida_grande":
    sys.stdout.write("x" * 200000)
    sys.stderr.write("y" * 200000)
elif modo == "sucesso":
    print("resultado fictício")
else:
    raise ValueError(modo)
