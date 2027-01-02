"""Trava das reservas da GPU: um processo por vez, no Windows (msvcrt) e fora dele (fcntl). Não toca na placa."""
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

pytest.importorskip("requests")
pytest.importorskip("psutil")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel_ia"))
import porteiro_gpu as pg  # noqa: E402


def test_quem_chega_depois_espera_a_trava(tmp_path):
    with patch.object(pg, "DIR", tmp_path), patch.object(pg, "_TRAVA", tmp_path / ".trava"):
        with pg._trava(), open(tmp_path / ".trava", "a+b") as outro:
            with pytest.raises(OSError):
                pg._travar(outro)
        with open(tmp_path / ".trava", "a+b") as outro:
            pg._travar(outro)
            pg._destravar(outro)


def test_no_windows_usa_msvcrt_no_primeiro_byte(tmp_path):
    ms = SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=Mock())
    with patch.object(pg, "msvcrt", ms), open(tmp_path / "t", "a+b") as f:
        f.write(b"abc")
        pg._travar(f)
        assert f.tell() == 0
        pg._destravar(f)
        assert [c.args[1:] for c in ms.locking.call_args_list] == [(2, 1), (0, 1)]


def test_fila_da_placa_e_a_da_pasta_principal():
    """Em 01/01/2027 uma tradução rodada num worktree não foi vista pelo Painel de IA, e os dois usaram a placa."""
    from trava_sessao import PRINCIPAL
    assert pg.DIR == PRINCIPAL / "painel_ia" / "_reservas_gpu"
    assert ".claude" not in pg.DIR.relative_to(PRINCIPAL).parts and (PRINCIPAL / ".git").is_dir()


@pytest.fixture
def fila(tmp_path):
    """Fila só do teste, com a placa fria e vazia."""
    with patch.object(pg, "DIR", tmp_path), patch.object(pg, "_TRAVA", tmp_path / ".trava"), \
            patch.object(pg.gs, "verificar_memoria"), patch.object(pg.gs, "ler", return_value=(0, 40)), \
            patch.object(pg, "_grande_carregado", return_value=True), patch.object(pg, "_manter_acordado") as acordado:
        yield SimpleNamespace(pasta=tmp_path, acordado=acordado, ocupada=lambda: len(list(tmp_path.glob("*.json"))))


def test_tarefa_longa_cede_a_vez_e_volta_quando_o_tutor_termina(fila):
    passos, entrou, dormir = [], threading.Event(), time.sleep

    def tutor():
        with pg.reservar("tutor"):
            passos.append("tutor entra")
            entrou.set()
            dormir(0.3)
            passos.append("tutor sai")

    def sono(s):          # a janela dura até o Tutor entrar; as outras esperas são curtas
        assert entrou.wait(20) if s == pg.JANELA_S else dormir(0.01) is None

    with patch.object(pg, "time", SimpleNamespace(time=time.time, time_ns=time.time_ns, strftime=time.strftime, sleep=sono)):
        with pg.reservar("tradução"):
            t = threading.Thread(target=tutor)
            t.start()
            dormir(0.2)
            passos.append("artigo")
            assert fila.ocupada() == 1
            pg.ceder()
            passos.append("artigo volta")
            assert fila.ocupada() == 1
        t.join()
    assert passos == ["artigo", "tutor entra", "tutor sai", "artigo volta"]
    assert fila.ocupada() == 0


def test_ceder_sem_reserva_nao_faz_nada(fila):
    with patch.object(pg.time, "sleep", side_effect=AssertionError):
        pg.ceder()


def test_lote_mantem_o_computador_acordado_entre_as_reservas(fila):
    with pg.acordado():
        for nome in ("a", "b"):
            with pg.reservar(nome):
                pass
            assert [c.args for c in fila.acordado.call_args_list] == [(True,)]
    assert [c.args for c in fila.acordado.call_args_list] == [(True,), (False,)]
