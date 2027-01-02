"""Trava das reservas da GPU: um processo por vez, no Windows (msvcrt) e fora dele (fcntl). Não toca na placa."""
import json
import os
import sys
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


def test_tarefa_longa_so_volta_depois_de_todos_os_que_esperam(fila):
    """Em 02/01/2027, com dois pedidos ao Tutor na fila, a tradução voltou entre um e outro, e o segundo esperou 6 min."""
    relogio, agenda = [0], {}

    def sono(s):
        relogio[0] += s
        nome, entra = agenda.get(relogio[0], ("", False))
        if entra:
            (fila.pasta / nome).write_text(json.dumps({"pid": os.getpid(), "nome": "tutor", "tipo": "grande"}))
        elif nome:
            (fila.pasta / nome).unlink()

    falso = SimpleNamespace(time=lambda: relogio[0], time_ns=time.time_ns, strftime=time.strftime, sleep=sono)
    with patch.object(pg, "time", falso):
        with pg.reservar("tutor"):
            assert relogio[0] == 0                                  # o Tutor entra na hora
        with pg.reservar("tradução", por_ultimo=True):
            assert relogio[0] == pg.JANELA_S
            relogio[0] = 100
            agenda.update({102: ("a.json", True), 110: ("a.json", False), 114: ("b.json", True), 120: ("b.json", False)})
            pg.ceder()
            assert relogio[0] == 126 and fila.ocupada() == 1        # 8 s depois de ver o segundo na placa pela última vez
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
