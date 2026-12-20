import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
pytest.importorskip("msvcrt", reason="tradutor do painel_ia só roda no Windows")
pytest.importorskip("requests")
import traduzir_artigo as T

PT = ("A síndrome de Pandora é a denominação proposta para a cistite idiopática felina quando se "
      "reconhece que a doença envolve alterações comportamentais, endócrinas e imunológicas, "
      "além da vesícula urinária, e o diagnóstico é de exclusão.")
EN = ("Feline idiopathic cystitis is a chronic disease of the lower urinary tract that is "
      "associated with stress, and the diagnosis is made by exclusion of other causes.")


def test_bloco_portugues_nao_vai_ao_modelo():
    assert T.bloco_ja_portugues(PT)
    assert not T.bloco_ja_portugues(EN)
    assert not T.bloco_ja_portugues("Fig. 1")


def test_artigo_trilingue_conta_como_portugues():
    # título e resumo em pt, en e es nas primeiras páginas, como no artigo do Romulo
    assert T.ja_em_portugues(PT * 3 + " " + EN)


def test_artigo_em_ingles_continua_sendo_traduzido():
    assert not T.ja_em_portugues(EN * 3)
