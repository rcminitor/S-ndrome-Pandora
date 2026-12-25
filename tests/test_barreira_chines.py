# -*- coding: utf-8 -*-
"""Nenhuma resposta do modelo local pode mostrar chinês que não estava no material enviado."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
import idioma  # noqa: E402
import revisao_portugues as rp  # noqa: E402


def test_troca_por_aviso_visivel_e_converte_pontuacao():
    assert idioma.limpar("", "efeito 显著 no gato，sim。") == f"efeito {idioma.REMOVIDO} no gato,sim."


def test_portugues_passa_igual_e_o_que_estava_no_original_fica():
    texto = "Não há diferença: 35 °C, µ = 0,5 — “ok”.\n| a | b |"
    assert idioma.limpar("", texto) == texto
    assert idioma.limpar("autor 王伟", "autor 王伟") == "autor 王伟"


def test_palavra_dividida_entre_pedacos_gera_um_aviso_so():
    limpador = idioma.Limpador()
    assert "".join(limpador.limpar(p) for p in ["efeito 显", "", "著", " alto"]) == f"efeito {idioma.REMOVIDO} alto"


def test_correcao_de_portugues_com_chines_e_descartada():
    propostas = [{"original": "os gato", "correcao": "os 猫"}, {"original": "os gato", "correcao": "os gatos"}]
    assert [p["correcao"] for p in rp.ler_resposta_modelo(json.dumps(propostas))] == ["os gatos"]
