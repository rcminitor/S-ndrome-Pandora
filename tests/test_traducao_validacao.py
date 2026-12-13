# -*- coding: utf-8 -*-
"""Validação da saída do tradutor e novas tentativas, sem GPU (Ollama simulado)."""
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

# O tradutor só roda no PC do Romulo (Windows + GPU): porteiro_gpu usa msvcrt.
pytest.importorskip("msvcrt", reason="tradutor do painel_ia só roda no Windows")
pytest.importorskip("requests")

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


def test_recusa_final_levanta_com_a_ultima_resposta():
    def falso(texto, sistema, seed=42):
        raise tl.ErroSaida("a resposta continua em inglês", "Smith J. (2020). A title.")

    with mock.patch.object(tl, "traduzir_pagina", side_effect=falso), mock.patch.object(tl.time, "sleep"):
        with pytest.raises(tl.ErroSaida) as exc:
            tl.traduzir_pagina_com_reset("x", "s")
    assert exc.value.saida == "Smith J. (2020). A title."


def test_bloco_recusado_entra_com_alerta_sem_parar_o_artigo():
    recusa = tl.ErroSaida("a resposta continua em inglês", "Smith J. (2020). A title.")
    with mock.patch.object(ta, "traduzir_pagina_com_reset", side_effect=recusa), \
         mock.patch.object(ta, "reservar"), mock.patch.object(ta, "checar_sentido", return_value=[]):
        trad, alertas = ta.traduzir_bloco("Smith J. (2020). A title.", "s", [])
    assert trad == "Smith J. (2020). A title."
    assert any("recusada" in a for a in alertas)


def test_pagina_recusada_nao_para_o_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(tl, "SAIDA", tmp_path)
    monkeypatch.setattr(tl, "extrair_paginas_pdf", lambda pdf: [(1, "References page"), (2, "Body page")])
    respostas = iter([tl.ErroSaida("a resposta continua em inglês", ""), "Página do corpo"])

    def falso(texto, sistema):
        r = next(respostas)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(tl, "traduzir_pagina_com_reset", falso)
    msg = tl.traduzir_pdf(tmp_path / "artigo.pdf", "s")
    texto = (tmp_path / "artigo.md").read_text(encoding="utf-8")
    assert msg.startswith("ok, 2 páginas novas")
    assert "recusada pela checagem" in texto and "References page" in texto and "Página do corpo" in texto


def test_descarregar_ollama_esvazia_todos_os_modelos():
    ps = mock.Mock()
    ps.json.return_value = {"models": [{"name": "qwen2.5:14b"}, {"name": "bge-m3:latest"}]}
    with mock.patch.object(ta.requests, "get", return_value=ps), mock.patch.object(ta.requests, "post") as post:
        ta.descarregar_ollama()
    descarregados = {c.kwargs["json"]["model"] for c in post.call_args_list}
    assert {"qwen2.5:14b", "bge-m3:latest"} <= descarregados
    assert all(c.kwargs["json"]["keep_alive"] == 0 for c in post.call_args_list)


def _blocos(*textos):
    return [{"o": t, "traduzir": True} for t in textos]


def test_cache_nao_reaproveita_traducao_de_outro_bloco(tmp_path):
    f = tmp_path / "blocos.json"
    antigos = _blocos("Cats were studied.", "Urine was collected.")
    f.write_text(json.dumps({"0": {"t": "Gatos foram estudados.", "origem": "gpu", "alertas": [], "h": ta._hash(antigos[0]["o"])},
                             "1": {"t": "A urina foi coletada.", "origem": "gpu", "alertas": [], "h": ta._hash(antigos[1]["o"])}}),
                 encoding="utf-8")
    # a divisão mudou: um bloco novo entrou na frente
    novos = _blocos("Abstract text.", "Cats were studied.", "Urine was collected.")
    assert ta.carregar_cache(f, novos) == {}
    assert set(ta.carregar_cache(f, antigos)) == {"0", "1"}


def test_cache_antigo_sem_hash_so_vale_se_alinhado(tmp_path):
    f = tmp_path / "blocos.json"
    blocos = [{"o": "Title", "traduzir": False}, {"o": "Cats were studied.", "traduzir": True}]
    f.write_text(json.dumps({"0": {"t": "Title", "origem": "original", "alertas": []},
                             "1": {"t": "Gatos foram estudados.", "origem": "gpu", "alertas": []}}), encoding="utf-8")
    assert ta.carregar_cache(f, blocos)["1"]["t"] == "Gatos foram estudados."
    deslocados = [{"o": "Journal", "traduzir": False}] + blocos
    assert ta.carregar_cache(f, deslocados) == {}


def test_bloco_so_com_numeros_fica_no_original():
    md = "## Abstract\n\n" + "Cats with cystitis were followed. " * 15 + "\n\n4224-0929\n\nMore text about cats here."
    bl = ta.dividir_blocos(md)
    assert [b["traduzir"] for b in bl if b["o"] == "4224-0929"] == [False]


def test_tabela_tem_teto_de_tokens_maior():
    tabela = "| a | b |\n|---|---|\n" + "| 10.5 | 22.1 |\n" * 100
    with mock.patch.object(tl.requests, "post") as post:
        tl._chamar(tabela, "s")
        tl._chamar("x" * len(tabela), "s")
    t, p = (c.kwargs["json"]["options"]["num_predict"] for c in post.call_args_list)
    assert t >= len(tabela) * 0.9 > p
