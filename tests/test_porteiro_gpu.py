"""Trava das reservas da GPU: um processo por vez, no Windows (msvcrt) e fora dele (fcntl). Não toca na placa."""
import sys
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
