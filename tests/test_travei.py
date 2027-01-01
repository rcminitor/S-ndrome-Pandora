# -*- coding: utf-8 -*-
"""Botão "Travei" da aba Estudo: um passo por trava; se vale ler, quem diz é a IA."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def test_travei_fica_na_aba_estudo_com_um_passo_por_trava():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    ini = html.index('id="secTravei"')
    assert html.index('id="tab-agentes"') < ini < html.index('id="ajudanteConteudo"')
    bloco = html[ini:html.index('id="ajudanteConteudo"')]
    itens = re.findall(r'<details name="travei" class="es-trava"><summary>[^<]+</summary><p>[^<]+</p></details>', bloco)
    assert len(itens) == 7
    assert '<summary>Não sei se vale ler</summary><div id="valeLerConteudo"></div>' in bloco   # leitura_comentada.js
