# -*- coding: utf-8 -*-
"""Validação da saída do tradutor e novas tentativas, sem GPU (Ollama simulado)."""
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
import traduzir_lote as tl  # noqa: E402
import traduzir_artigo as ta  # noqa: E402

ORIG = "Cats with idiopathic cystitis showed higher stress scores than healthy controls. " * 4
PT = "Gatos com cistite idiopática mostraram escores de estresse mais altos que os controles saudáveis. " * 4


def test_cortada_no_limite_e_recusada():
    with pytest.raises(tl.ErroSaida, match="cortada"):
        tl.validar_saida(ORIG, PT, {"done_reason": "length"})


def test_vazia_curta_e_em_ingles_sao_recusadas():
    with pytest.raises(tl.ErroSaida, match="vazia"):
        tl.validar_saida(ORIG, "", {"done_reason": "stop"})
    with pytest.raises(tl.ErroSaida, match="curta"):
        tl.validar_saida(ORIG, "Gatos com cistite.", {"done_reason": "stop"})
    with pytest.raises(tl.ErroSaida, match="inglês"):
        tl.validar_saida(ORIG, ORIG, {"done_reason": "stop"})


def test_boa_traducao_passa_e_avisa_contexto_cheio(capsys):
    tl.validar_saida(ORIG, PT, {"done_reason": "stop", "prompt_eval_count": 8000})
    assert "contexto" in capsys.readouterr().out


def test_erro_de_saida_nao_recarrega_modelo():
    chamadas = iter([tl.ErroSaida("curta"), "tradução boa"])

    def falso(texto, sistema, seed=42):
        r = next(chamadas)
        if isinstance(r, Exception):
            raise r
        return r

    with mock.patch.object(tl, "traduzir_pagina", side_effect=falso), \
         mock.patch.object(tl, "reiniciar_modelo") as reiniciar, mock.patch.object(tl.time, "sleep"):
        assert tl.traduzir_pagina_com_reset("x", "s") == "tradução boa"
    reiniciar.assert_not_called()


def test_erro_de_modelo_recarrega():
    chamadas = iter([tl.ErroModelo("conexão"), "ok"])

    def falso(texto, sistema, seed=42):
        r = next(chamadas)
        if isinstance(r, Exception):
            raise r
        return r

    with mock.patch.object(tl, "traduzir_pagina", side_effect=falso), \
         mock.patch.object(tl, "reiniciar_modelo") as reiniciar:
        assert tl.traduzir_pagina_com_reset("x", "s") == "ok"
    reiniciar.assert_called_once()


def test_seed_muda_a_cada_tentativa():
    seeds = []

    def falso(texto, sistema, seed=42):
        seeds.append(seed)
        raise tl.ErroSaida("ruim")

    with mock.patch.object(tl, "traduzir_pagina", side_effect=falso), mock.patch.object(tl.time, "sleep"):
        with pytest.raises(tl.ErroSaida):
            tl.traduzir_pagina_com_reset("x", "s")
    assert len(set(seeds)) == 3


def test_frases_nao_corta_em_abreviacao():
    f = ta.frases("Smith et al. found it. See Fig. 2 for details. Done!")
    assert f == ["Smith et al. found it.", "See Fig. 2 for details.", "Done!"]


def test_checagem_de_sentido_avisa_quando_falha():
    with mock.patch("indexar.gerar_embedding", side_effect=RuntimeError("sem bge-m3")):
        alertas = ta.checar_sentido("increase", "aumento")
    assert any("não rodou" in a for a in alertas)
