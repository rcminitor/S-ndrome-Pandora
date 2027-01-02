# -*- coding: utf-8 -*-
"""Validação da saída do tradutor e novas tentativas, sem GPU (Ollama simulado)."""
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

pytest.importorskip("requests")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "painel_ia"))
import traduzir_artigo as ta  # noqa: E402

tl = ta  # o motor (antes em traduzir_lote.py) agora mora em traduzir_artigo.py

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


def test_cache_de_bloco_junto_no_original_vale_para_os_dois_pedacos(tmp_path):
    a = {"o": "Acknowledgements", "traduzir": True, "refs": False}
    b = {"o": "References Birder, L.A., 2005.", "traduzir": False, "refs": True}
    junto = "Acknowledgements References Birder, L.A., 2005."
    f = tmp_path / "blocos.json"
    entrada = {"t": junto, "origem": "original", "h": ta._hash(junto)}
    f.write_text(json.dumps({"0": entrada}), encoding="utf-8")
    assert [c["t"] for c in ta.carregar_cache(f, [a, b]).values()] == [a["o"], b["o"]]
    f.write_text(json.dumps({"0": {**entrada, "origem": "gpu"}}), encoding="utf-8")
    assert ta.carregar_cache(f, [a, b]) == {}


def test_rotulo_reference_nao_abre_lista_de_referencias():
    texto = "Cats with cystitis were followed. " * 15
    for rotulo in ("Reference-Target Sequence", "## Reference Point"):
        bl = ta.dividir_blocos(f"## Abstract\n\n{texto}\n\n{rotulo}\n\n{texto}")
        assert bl[-1]["traduzir"], rotulo
    for titulo in ("## References", "**REFERENCES**", "## 7. References", "References cited", "References  \n1. Ballstaedt L"):
        bl = ta.dividir_blocos(f"## Abstract\n\n{texto}\n\n{titulo}\n\nSmith J. Cats and stress.")
        assert not bl[-1]["traduzir"], titulo


def test_references_do_sumario_nao_abre_lista():
    texto = "Cats with idiopathic cystitis show signs that recur under environmental stress."
    bl = ta.dividir_blocos(f"## Abstract\n\n{texto}\n\n## References\n\n## 1 Introduction\n\n{texto}\n\n"
                           "## References\n\nSmith J. Cats and stress.")
    assert bl[4]["traduzir"] and not bl[4]["refs"]
    assert bl[-1]["refs"]


def test_suplemento_depois_das_referencias_e_traduzido():
    texto = "Cats with cystitis were followed. " * 15
    bl = ta.dividir_blocos(f"## Abstract\n\n{texto}\n\n## References\n\nSmith J. Cats and stress.\n\n"
                           f"## Supplementary Information\n\n{texto}\n\n## References\n\nJones K. More cats.")
    assert [b["traduzir"] for b in bl] == [True, True, False, False, True, True, False, False]


def test_referencia_perdida_depois_do_suplemento_fica_no_original():
    texto = "Cats with cystitis were followed. " * 15
    perdida = "Xu, Z., Huo, Y., Grbic, S., et al. (2018). Less is more: view classification. MICCAI 11071."
    bl = ta.dividir_blocos(f"## Abstract\n\n{texto}\n\n## References\n\nSmith J. Cats.\n\n"
                           f"## Supplementary material\n\n{texto}\n\n{perdida}")
    assert [b["traduzir"] for b in bl[-2:]] == [True, False]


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


def test_marcador_inventado_volta_a_ser_a_citacao_do_original():
    trad, alertas = ta.consertar_citacoes("studies [10, 11], but claims [12].", "estudos [[M3]], mas [[M3]].", 0)
    assert trad == "estudos [10, 11], mas [12]."
    assert alertas


def test_marcador_inventado_sem_citacao_sai_e_marcador_real_fica():
    assert ta.consertar_citacoes("non-standard", "não padronizados [[M3]]", 0)[0] == "não padronizados"
    assert ta.consertar_citacoes("formula $x$ [2].", "fórmula [[M0]] [2].", 1) == ("fórmula [[M0]] [2].", [])


def test_citacao_com_colchete_dobrado_volta_ao_simples():
    trad, alertas = ta.consertar_citacoes("surgeon [1, 14]; studies [1–5].", "veterinário [[1], [14]]; estudos [[1–5]].", 0)
    assert trad == "veterinário [1, 14]; estudos [1–5]." and alertas == []


def test_traducao_duet_acha_nome_truncado(tmp_path, monkeypatch):
    (tmp_path / "Review of applications of deep — tradução.pdf").write_bytes(b"")
    monkeypatch.setattr(ta, "DUET", tmp_path)
    achado = ta.traducao_duet(Path("PDF/x/Review of applications of deep learning in cats.pdf"))
    assert achado and achado.name.startswith("Review of applications")
    assert ta.traducao_duet(Path("PDF/x/Outro artigo.pdf")) is None


def test_chines_e_recusado_mas_o_que_ja_estava_no_original_fica():
    with pytest.raises(tl.ErroSaida, match="chineses"):
        tl.validar_saida(ORIG, PT + "显著", {"done_reason": "stop"})
    tl.validar_saida(ORIG + "王伟", PT + "王伟", {"done_reason": "stop"})


@pytest.mark.parametrize("sep", [" ", "\n"])
def test_chines_insistente_nunca_chega_ao_bloco(sep):
    def falso(texto, sistema, seed=42):
        if "stress" in texto:
            raise tl.ErroSaida("a resposta trouxe caracteres chineses", "Gatos com 压力.")
        return "Os controles estavam bem."

    with mock.patch.object(ta, "traduzir_pagina", side_effect=falso), mock.patch.object(ta.time, "sleep"), \
         mock.patch.object(ta, "checar_sentido", return_value=[]):
        trad, alertas = ta.traduzir_bloco(f"Cats had stress.{sep}Controls were fine.", "s", [])
    assert trad == f"Cats had stress.{sep}Os controles estavam bem."
    assert any("chineses" in a for a in alertas)


def test_bloco_antigo_com_chines_e_refeito(tmp_path):
    blocos = _blocos("Cats had stress.")
    pasta = tmp_path / "x"
    pasta.mkdir()
    (pasta / "blocos.json").write_text(json.dumps(
        {"0": {"t": "Gatos com 压力.", "alertas": [], "origem": "gpu", "h": ta._hash(blocos[0]["o"])}}),
        encoding="utf-8")
    with mock.patch.object(ta, "TRAB", tmp_path), mock.patch.object(ta.gpu, "verificar"), \
         mock.patch.object(ta, "traduzir_bloco", return_value=("Gatos tinham estresse.", [])):
        assert ta.traduzir_blocos("x", blocos)["0"]["t"] == "Gatos tinham estresse."


def test_rodada_nova_nao_apaga_bloco_revisado(tmp_path):
    pasta = tmp_path / "x"
    pasta.mkdir()
    blocos = [{"o": "Cats were stressed.", "traduzir": True}, {"o": "Lima, Peru. Early detection.", "traduzir": False},
              {"o": "Dogs were calm.", "traduzir": False}]
    antes = {"0": {"t": "Gatos estressados.", "origem": "revisado", "alertas": [], "h": ta._hash(blocos[0]["o"])},
             "1": {"t": "Lima, Peru. Detecção precoce.", "origem": "revisado", "alertas": [], "h": ta._hash(blocos[1]["o"])},
             "2": {"t": "Cães calmos.", "origem": "gpu", "alertas": [], "h": ta._hash(blocos[2]["o"])}}
    (pasta / "blocos.json").write_text(json.dumps(antes), encoding="utf-8")
    with mock.patch.object(ta, "TRAB", tmp_path), mock.patch.object(ta, "traduzir_bloco") as gpu:
        depois = ta.traduzir_blocos("x", blocos)
    gpu.assert_not_called()
    assert depois["0"] == antes["0"] and depois["1"] == antes["1"]
    assert depois["2"]["t"] == "Dogs were calm."
    assert json.loads((pasta / "blocos.anterior.json").read_text(encoding="utf-8")) == antes


def test_titulo_que_ficou_em_ingles_gera_alerta():
    for t in ("## V. DISCUSSION AND LIMITATIONS", "The best results are highlighted in bold.", "## S2 Dataset Inventory"):
        assert any("ficou em inglês" in a for a in ta.checar(t, t, [])), t
    for t in ("SonoBase SAM2 MedSAM2", "| the | of |", "[1] Smith J. The cat.", "A revisão não foi feita, mas de novo."):
        assert not any("ficou em inglês" in a for a in ta.checar(t, t, [])), t


def test_titulo_em_maiusculas_nao_e_sigla():
    assert not ta.checar("THE SEGMENTATION RESULT", "O RESULTADO DA SEGMENTAÇÃO", [])
    assert any("MRI" in a for a in ta.checar("The MRI was used in cats.", "O exame foi usado em gatos.", []))


def test_sentido_aceita_sinonimo_e_ainda_pega_inversao():
    with mock.patch.dict("sys.modules", {"indexar": mock.Mock(gerar_embedding=mock.Mock(side_effect=OSError))}):
        def direcao(o, t):
            return [a for a in ta.checar_sentido(o, t) if "indica" in a]
        assert not direcao("TFSeg outperforms the others.", "O TFSeg teve desempenho maior que os outros.")
        assert not direcao("Stress was higher.", "O estresse foi superior.")
        assert not direcao("A training-free method.", "Um método sem treinamento.")
        assert direcao("Stress increased in cats.", "O estresse reduziu nos gatos.")
        assert direcao("Cats did not improve.", "Os gatos melhoraram.")


def test_numero_de_aprovacao_nao_dispara_negacao():
    with mock.patch.dict("sys.modules", {"indexar": mock.Mock(gerar_embedding=mock.Mock(side_effect=OSError))}):
        alertas = ta.checar_sentido("Approval No. NON2024-172.", "Aprovação nº NON2024-172.")
    assert not any("negação" in a for a in alertas)


def test_titulo_markdown_pula_embedding_mas_mantem_direcao():
    with mock.patch("indexar.gerar_embedding") as emb:
        alertas = ta.checar_sentido("## 2.2 Measurements", "## 2.2 Medições")
    emb.assert_not_called()
    assert alertas == []


def test_alerta_critico_filtra_retraducao(tmp_path):
    pasta = tmp_path / "x"
    pasta.mkdir()
    blocos = _blocos("Cats were studied.")
    with mock.patch.object(ta, "TRAB", tmp_path), mock.patch.object(ta.gpu, "verificar"), \
         mock.patch.object(ta, "traduzir_bloco", return_value=("Gatos foram estudados.", ["siglas ausentes: MRI"])) as tb:
        ta.traduzir_blocos("x", blocos)
    assert tb.call_count == 1  # alerta leve não retraduz na GPU


def test_tex_tabela_preserva_barra_vertical_em_formula(tmp_path):
    linhas = ["| Métrica | Fórmula |", "|---|---|", "| Condicional | $P(y|x)$ |"]
    tex = ta.tex_tabela(linhas, tmp_path)
    assert "$P(y|x)$" in tex
    assert tex.count("$") % 2 == 0


def test_sinais_de_menor_e_maior_nao_apagam_o_texto_entre_eles(tmp_path):
    for orig in ("p < 0,05 no grupo A e AUC > 0,8", "p &lt; 0,05 no grupo A e AUC &gt; 0,8"):
        assert ta.tex_inline(orig, tmp_path) == "p < 0,05 no grupo A e AUC > 0,8"
    assert ta.tex_inline("<sua razão sobre o exame> fim", tmp_path) == "<sua razão sobre o exame> fim"
    assert ta.tex_inline("<1 ano ou >7 anos", tmp_path) == "<1 ano ou >7 anos"
    assert ta.tex_inline("Smith &amp; Jones", tmp_path) == r"Smith \& Jones"
    html = '<span id="p1"></span>ok <b>forte</b> <a href="x">elo</a> <!-- nota -->x<sup>2</sup>'
    assert ta.tex_inline(html, tmp_path) == r"ok forte elo x\textsuperscript{2}"


def test_pdf_mantem_numeracao_aspas_e_tabela_longa(tmp_path):
    tex = ta.md_para_tex(["24. Silva, A.\n25. Souza, B.", "- item solto", "| A | B |\n|---|---|\n| 1 | 2 |"], "t", tmp_path)
    assert r"\item[24.] Silva, A." in tex and r"\item[25.] Souza, B." in tex
    assert r"\item item solto" in tex
    assert r'\shorthandoff{"}' in tex
    assert r"\begin{xltabular}" in tex and "tabularx" not in tex
    nomes = ta.tex_tabela(["| multi_gpt | IC |", "|---|---|", r"| $\left(x\right)$ | 0,94(0,87) |"], tmp_path)
    assert r"multi\_\allowbreak{}gpt" in nomes and r"0,94\allowbreak{}(0,87)" in nomes
    assert r"$\left(x\right)$" in nomes
    refs = ta.md_para_tex(["6. Anaya, A. Unlocked 26,\n100723. https://doi.org/x\\_1 (2021).\n7. Rajaraman, S.\\*"], "t", tmp_path)
    assert r"\item[6.] Anaya, A. Unlocked 26, 100723. https://doi.org/x\_1 (2021)." in refs
    assert r"\item[7.] Rajaraman, S.*" in refs and "textbackslash" not in refs


def test_tex_inline_protege_chaves_e_figuras_ausentes(tmp_path):
    quebrada = ta.tex_inline(r"valor $d_{\mathrm{a}$ ok", tmp_path)
    assert "$" not in quebrada
    seta = ta.tex_inline(r"DSC $\uparrow\$", tmp_path)
    assert r"$\uparrow$" in seta and r"\$" not in seta
    url = ta.tex_inline("![fig](https://example.com/fig1.jpg)", tmp_path)
    assert r"\includegraphics" not in url
    assert "indispon" in url


def test_md_para_tex_quebra_linha_gigante(tmp_path):
    longo = "palavra " * 1000
    tex = ta.md_para_tex([longo], "titulo", tmp_path)
    assert max(len(l) for l in tex.splitlines()) <= 1600


def test_md_para_tex_separa_partes_de_bloco_revisado(tmp_path):
    bloco = "## Resumo\nPrimeiro parágrafo.\n\nSegundo parágrafo.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\nNota.\n"
    tex = ta.md_para_tex([bloco, "<!-- sobra -->"], "titulo", tmp_path)
    assert r"\section*{Resumo}" in tex
    assert r"\#" not in tex and "sobra" not in tex
    assert r"\begin{xltabular}" in tex
    assert "Primeiro parágrafo.\n\nSegundo parágrafo." in tex


def test_pedacos_quebra_tabela_gigante_por_linhas_e_limita_num_predict():
    linha = "| " + ("col " * 10) + (" " * 80) + " | 12.3 |"
    sep = "|" + ("-" * 150) + "|" + ("-" * 150) + "|"
    tabela = "\n".join([linha, sep] + [linha] * 80)
    partes = ta.pedacos(tabela)
    assert len(partes) >= 2
    assert all(len(p) <= ta.MAX_BLOCO for p in partes)
    assert "----" not in partes[0]
    with mock.patch.object(tl.requests, "post") as post:
        tl._chamar("| a | b |\n" * 1000, "s")
    assert post.call_args.kwargs["json"]["options"]["num_predict"] <= 4096


def test_filtrar_glossario_envia_so_termos_presentes_no_bloco():
    glos = "\n".join([
        "feline idiopathic cystitis (FIC) = cistite idiopática felina (CIF)",
        "litter box = caixa de areia",
        "rehoming (shelter cats) = readoção",
        "thioredoxin = tiorredoxina",
    ])
    filtrado = ta.filtrar_glossario(glos, "Cats with FIC avoided the litter boxes during rehoming.")
    assert "cistite idiopática felina" in filtrado
    assert "caixa de areia" in filtrado
    assert "readoção" in filtrado
    assert "tiorredoxina" not in filtrado



def test_formatar_citacoes_grudadas_poe_colchetes_sem_falso_positivo():
    entrada = (
        "Também se recomenda deixar um rádio ligado para habituar os gatos a mudanças súbitas "
        "de som e a vozes humanas,107 há quase um século.2 Em 40% a 60% dos gatos,4,5 "
        "em práticas veterinárias primárias.1-4 e na cistite (CIF).1"
    )
    esperado = (
        "Também se recomenda deixar um rádio ligado para habituar os gatos a mudanças súbitas "
        "de som e a vozes humanas,[107] há quase um século.[2] Em 40% a 60% dos gatos,[4,5] "
        "em práticas veterinárias primárias.[1-4] e na cistite (CIF).[1]"
    )
    assert ta.formatar_citacoes_grudadas(entrada) == esperado
    # Não altera versões, apêndices, abreviações, decimais, fórmulas nem URLs
    intacto = "Usando CS4 v.4, Apêndice A.2, Fig.2, p = 0,05, 10,5 mg, $x.2$ e https://site.org/artigo.1"
    assert ta.formatar_citacoes_grudadas(intacto) == intacto


def test_citacao_grudada_formatada_nao_dispara_alerta_de_numero_novo():
    orig = "Playing a radio habituates cats to human voices,107 for nearly a century.2"
    trad_colchete = "Deixar um rádio ligado habitua gatos a vozes humanas,[107] há quase um século.[2]"
    trad_sup = "Deixar um rádio ligado habitua gatos a vozes humanas,<sup>107</sup> há quase um século.<sup>2</sup>"
    assert not any("números" in a for a in ta.checar(orig, trad_colchete, []))
    assert not any("números" in a for a in ta.checar(orig, trad_sup, []))


def test_prompts_de_traducao_e_revisao_orientam_citacoes_grudadas(tmp_path, monkeypatch):
    assert "vozes humanas" in ta.SISTEMA_EXTRA or "humanas,[107]" in ta.SISTEMA_EXTRA
    assert "sobrescrito" in ta.SISTEMA_EXTRA
    monkeypatch.setattr(ta, "SAIDA", tmp_path)
    blocos = [{"o": "Cats,107", "traduzir": True}]
    cache = {"0": {"t": "Gatos,107", "alertas": ["teste"]}}
    ta.escrever_checagem_e_revisao("artigo", blocos, cache)
    rev = (tmp_path / "artigo_PARA_REVISAO.md").read_text(encoding="utf-8")
    assert "vozes humanas,107" in rev and "<sup>107</sup>" in rev


def test_referencias_inline_e_coladas_no_meio_ficam_no_original():
    corpo = "Cats with idiopathic cystitis showed higher stress scores than controls. " * 12
    casos = [
        f"## Abstract\n\n{corpo}\n\nREFERENCES [1] C. Ladha, N. Hammerla, \"Dog's life,\" 2013.",
        f"## Abstract\n\n{corpo}\n\n6. REFERENCES [1] X. Xiong, L. Zheng, \"Breast cancer,\" 2024.",
        f"## Abstract\n\n{corpo}\n\nReferences Antonelli, M., Reinke, A., 2022. Medical segmentation.",
        f"## Abstract\n\n{corpo}\n\nReferences Altman DG (1991) Practical Statistics for Medical Research.",
    ]
    for md in casos:
        bl = ta.dividir_blocos(md)
        assert not bl[-1]["traduzir"] and bl[-1]["refs"], md[-60:]

    # Coladas no fim de Agradecimentos/Conclusão: separa o texto (traduzível) das referências (original)
    md_meio = (
        f"## Abstract\n\n{corpo}\n\n{corpo}\n\n"
        "We thank the team for discussions. REFERENCES [1] L. Zhang et al., \"Ultrasound patch,\" 2023."
    )
    bl_meio = ta.dividir_blocos(md_meio)
    assert bl_meio[-2]["traduzir"] and not bl_meio[-2]["refs"]
    assert "discussions." in bl_meio[-2]["o"]
    assert not bl_meio[-1]["traduzir"] and bl_meio[-1]["refs"]
    assert bl_meio[-1]["o"].startswith("REFERENCES [1]")

    # Singular "Reference [33]" em prosa NÃO pode abrir lista de referências
    md_prosa = f"## Abstract\n\n{corpo}\n\nReference [33] demonstrated that the module improves accuracy.\n\n{corpo}"
    bl_prosa = ta.dividir_blocos(md_prosa)
    assert all(b["traduzir"] and not b["refs"] for b in bl_prosa)


def test_prompts_proibem_traduzir_referencias(tmp_path, monkeypatch):
    assert "NUNCA traduza referências bibliográficas" in ta.SISTEMA_EXTRA
    monkeypatch.setattr(ta, "SAIDA", tmp_path)
    blocos = [{"o": "Cats were studied.", "traduzir": True}]
    cache = {"0": {"t": "Gatos foram estudados.", "alertas": ["teste"]}}
    ta.escrever_checagem_e_revisao("artigo", blocos, cache)
    rev = (tmp_path / "artigo_PARA_REVISAO.md").read_text(encoding="utf-8")
    assert "Referências bibliográficas NUNCA podem ser traduzidas" in rev


def test_md_para_tex_respeita_quebra_de_linha(tmp_path):
    tex = ta.md_para_tex(["fim da 18.  \n19. Zhu L. Um.  \n20. Tai Y. Dois."], "titulo", tmp_path)
    assert "fim da 18.\n\n19. Zhu L. Um.\n\n20. Tai Y. Dois." in tex


def test_revisao_remove_sobra_de_figura(tmp_path, monkeypatch):
    monkeypatch.setattr(ta, "SAIDA", tmp_path)
    monkeypatch.setattr(ta, "TRAB", tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "blocos.json").write_text('{"0": {"t": "igh atriu", "origem": "original"}, "1": {"t": "x", "alertas": ["y"]}}', encoding="utf-8")
    (tmp_path / "a_REVISADO.md").write_text("### Bloco 0\n[REMOVER]\n\n### Bloco 1\ntexto certo\n", encoding="utf-8")
    assert ta.aplicar_revisao("a") == 2
    cache = ta.json.loads((tmp_path / "a" / "blocos.json").read_text(encoding="utf-8"))
    assert cache["0"]["t"] == "" and cache["1"]["t"] == "texto certo"


def test_simbolo_fora_da_fonte_vai_para_a_fonte_de_simbolos(tmp_path):
    tex = ta.md_para_tex(["erro ≤11,6% na “bexiga” – SpO₂, fibras Aδ e $p ≤ 0,05$"], "titulo", tmp_path)
    assert r"\newfontfamily\simb" in tex
    assert r"erro {\simb ≤}11,6\% na “bexiga” – SpO{\simb ₂}, fibras A{\simb δ}" in tex
    assert r"$p \text{\simb ≤} 0,05$" in tex


def test_artigo_longo_cede_a_placa_de_tempos_em_tempos(tmp_path):
    relogio = [0]

    def traduz(orig, *_):
        relogio[0] += 100
        return PT, []

    blocos = [{"o": ORIG + str(i), "traduzir": True} for i in range(5)]
    (tmp_path / "x").mkdir()
    with mock.patch.object(ta, "TRAB", tmp_path), mock.patch.object(ta, "ler_glossario", return_value=""), \
            mock.patch.object(ta, "pares_glossario", return_value=[]), mock.patch.object(ta.gpu, "verificar"), \
            mock.patch.object(ta, "traduzir_bloco", side_effect=traduz), \
            mock.patch.object(ta.time, "time", lambda: relogio[0]), \
            mock.patch.object(ta, "ceder", side_effect=lambda: cedeu.append(relogio[0])):
        cedeu = []
        ta.traduzir_blocos("x", blocos)
    assert cedeu == [200, 400]          # a cada 180 s ou no primeiro trecho depois disso


def rodar_lote(tmp_path, monkeypatch, *args, **trocas):
    """main() com dois artigos, sem placa: devolve o código de saída e, a cada passo, se a fila estava com a tradução."""
    import porteiro_gpu as pg
    passos = []
    marca = lambda nome: passos.append((nome, len(list(tmp_path.glob("*.json"))) == 1))  # noqa: E731
    programa = tmp_path / "programa.exe"
    programa.touch()
    for alvo, nome, valor in [
        (pg, "DIR", tmp_path), (pg, "JANELA_S", 0), (pg, "_TRAVA", tmp_path / ".trava"), (pg, "_manter_acordado", lambda ligar: passos.append(("acordado", ligar))),
        (pg, "_grande_carregado", lambda modelo="": True), (pg.gs, "verificar_memoria", lambda: None), (pg.gs, "ler", lambda: (0, 40)),
        (ta.gpu, "esperar_vram_livre", lambda: None), (ta.requests, "get", lambda *a, **k: mock.Mock()),
        (ta, "MARKER", programa), (ta, "TECTONIC", programa), (ta, "SAIDA", tmp_path / "saida"),
        (ta, "ler_estado", dict), (ta, "gravar_estado", lambda est: None), (ta, "listar", lambda a: [Path("a.pdf"), Path("b.pdf")]),
        (ta, "traducao_duet", lambda pdf: None), (ta, "descarregar_ollama", lambda: marca("descarrega")),
        (ta.time, "sleep", lambda s: marca("pausa")), (ta, "preparar", lambda pdf, est: marca("extrai " + pdf.stem)),
        (ta, "traduzir_e_montar", lambda pdf, est: marca("traduz " + pdf.stem) or "ok"), *trocas.get("trocas", []),
    ]:
        monkeypatch.setattr(alvo, nome, valor)
    monkeypatch.setattr(sys, "argv", ["traduzir_artigo.py", *args])
    return ta.main(), passos


def test_lote_solta_a_placa_em_toda_pausa_e_so_mexe_no_modelo_com_a_vez(tmp_path, monkeypatch):
    saida, passos = rodar_lote(tmp_path, monkeypatch)
    assert saida == 0
    assert [p for p, _ in passos if p[:6] in ("extrai", "traduz")] == ["extrai a", "extrai b", "traduz a", "traduz b"]
    for nome, tem_a_vez in passos:
        if nome != "acordado":
            assert tem_a_vez is (nome != "pausa"), nome
    assert [v for n, v in passos if n == "acordado"] == [True, False]      # o lote inteiro, inclusive as pausas
    assert passos[-1] == ("acordado", False) and not list(tmp_path.glob("*.json"))


def test_lote_para_quando_a_placa_nao_volta(tmp_path, monkeypatch, capsys):
    def sem_vez(pdf, est):
        raise ta.GpuOcupada("GPU ocupada para 'tradução': já há uma tarefa grande na GPU: dossiê")
    saida, passos = rodar_lote(tmp_path, monkeypatch, trocas=[(ta, "traduzir_e_montar", sem_vez)])
    assert saida == 4 and "dossiê" in capsys.readouterr().out
    assert passos[-1] == ("acordado", False) and not list(tmp_path.glob("*.json"))


def test_segundo_lote_nao_roda_junto(tmp_path, monkeypatch, capsys):
    import porteiro_gpu as pg
    monkeypatch.setattr(pg, "DIR", tmp_path)
    with pg.sozinho("lote de tradução"):
        saida, passos = rodar_lote(tmp_path, monkeypatch, trocas=[(ta, "gravar_estado", lambda est: pytest.fail("gravou o estado"))])
    assert (saida, passos) == (4, []) and "Já há outro" in capsys.readouterr().out
    assert rodar_lote(tmp_path, monkeypatch)[0] == 0      # o primeiro saiu: a vez é livre
