"""O dia no Tutor: datas lidas do painel.js, blocos, fechamento, mudanças de data, cobrança e calendário.
Relógio fixo e banco temporário; o plano de mentira abaixo tem o mesmo formato do painel.js."""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_ia"))
import tutor_rotina as rotina  # noqa: E402

PLANO = """(function () {
  const CRONOGRAMA_PADRAO = [
    etapa('crono-q1', 'Capítulos 1 a 3', 'artigo', 'Artigo', '2027-01-04', '2027-01-22', 'Rascunho.'),
    etapa('crono-q2', 'Método', 'artigo', 'Artigo', '2027-01-25', '2027-02-05', ''),
    etapa('crono-6', 'Qualificação', 'tese', 'Tese', '2027-05-31', '2027-05-31', 'Data fixa.', { prazoLimite: '2027-05-31' }),
  ];
  const QUALIFICACAO = '2027-05-31';
  const ATE_A_QUALIFICACAO = /^crono-(q[0-7]a?|2|3)$/;
  const CRONOGRAMA_AJUSTES = [
    ['pandora.cronograma.ajuste-20261226', ['crono-q2', 'crono-6']],
  ];
  const ROTINA_INICIO = '2026-12-21', ROTINA_FIM = '2027-05-28';
  const ROTINA_DIA = [
    ['06:00', '07:30', 'gatos', 'Gatos'],
    ['08:00', '09:30', 'escrita', 'Escrita 1'],
    ['11:30', '12:30', 'leitura', 'Leitura 1'],
  ];
  const META_FOCO = { escrita: 6 * 3600, leitura: 3 * 3600 };
  const DURACAO_FOCO = { escrita: 90 * 60, leitura: 60 * 60 };
})();
"""


def terca(hora: int, minuto: int = 0, dia: int = 5) -> datetime:
    return datetime(2027, 1, dia, hora, minuto)      # 05/01/2027 é uma terça-feira, dentro da rotina


@pytest.fixture
def plano(tmp_path):
    js = tmp_path / "painel.js"
    js.write_text(PLANO, encoding="utf-8")
    return js


@pytest.fixture
def db(tmp_path):
    return tmp_path / "rotina.db"


def ver(db, plano, agora, **mais):
    return rotina.hoje(db, agora, painel_js=plano, **mais)


def test_le_o_mesmo_plano_que_o_navegador():
    """O Python lê o painel.js de verdade e tem de achar o mesmo que o JavaScript."""
    js = (RAIZ / "painel.js").read_text(encoding="utf-8")

    def trecho(inicio, fim):
        i = js.index(inicio)
        return js[i:js.index(fim, i)]

    codigo = (trecho("  const etapa = (id, nome,", "  let cronograma = lerArray(")
              + trecho("  const ROTINA_INICIO", "  const NOME_FOCO")
              + "console.log(JSON.stringify({CRONOGRAMA_PADRAO, QUALIFICACAO, ROTINA_INICIO, ROTINA_FIM,"
                " ROTINA_DIA, META_FOCO, DURACAO_FOCO}));")
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    do_site = json.loads(r.stdout)
    lido = rotina.ler_plano(RAIZ / "painel.js")

    campos = ("id", "nome", "cat", "inicio", "prazo", "obs", "concluido")
    assert [[e[c] for c in campos] for e in lido["etapas"]] == [[e[c] for c in campos] for e in do_site["CRONOGRAMA_PADRAO"]]
    assert lido["qualificacao"] == do_site["QUALIFICACAO"]
    assert (lido["rotina_inicio"], lido["rotina_fim"]) == (do_site["ROTINA_INICIO"], do_site["ROTINA_FIM"])
    assert [list(b) for b in lido["blocos"]] == do_site["ROTINA_DIA"]
    assert (lido["metas"], lido["duracoes"]) == (do_site["META_FOCO"], do_site["DURACAO_FOCO"])
    assert lido["ajustes"]["crono-6"] == int(datetime(2026, 12, 26).timestamp() * 1000)


def test_bloco_continua_o_mesmo_e_menos_de_um_minuto_nao_conta(db, plano):
    assert rotina.comecar(db, "escrita", terca(8, 15), plano) == ""
    assert "Já havia" in rotina.comecar(db, "leitura", terca(8, 16), plano)
    assert rotina.parar(db, datetime(2027, 1, 5, 8, 15, 30)) == "Menos de um minuto: não contei."
    rotina.comecar(db, "escrita", terca(8, 15), plano)
    assert rotina.parar(db, terca(9)) == "Escrita: 45 min contados."
    assert rotina.parar(db, terca(9)) == "O bloco já tinha terminado."
    with pytest.raises(ValueError):
        rotina.comecar(db, "gatos", terca(8, 15), plano)


def test_bloco_esquecido_ligado_conta_so_a_duracao_dele(db, plano):
    rotina.comecar(db, "leitura", terca(11, 30), plano)
    e = ver(db, plano, terca(15))
    assert e["foco"]["leitura"] == 3600 and e["ativo"] is None


def test_cobra_o_bloco_parado_depois_de_dez_minutos_e_a_folga_cala(db, plano):
    assert ver(db, plano, terca(8, 9))["cobrancas"] == []
    e = ver(db, plano, terca(8, 15))
    assert [c["chave"] for c in e["cobrancas"]] == ["comecar:2027-01-05:08:00"]
    assert e["faca_agora"]["acao"] == "comecar" and e["faca_agora"]["tipo"] == "escrita"
    rotina.marcar_folga(db, True, terca(8, 15))
    e = ver(db, plano, terca(8, 15))
    assert e["folga"] and not e["cobrancas"] and e["faca_agora"]["titulo"] == "Hoje é folga"


def test_depois_dos_blocos_pede_o_fechamento_e_o_passo_volta_no_dia_seguinte(db, plano):
    e = ver(db, plano, terca(13))
    assert "fechar:2027-01-05" in [c["chave"] for c in e["cobrancas"]] and e["faca_agora"]["acao"] == "fechar"
    rotina.fechar_dia(db, "", "li dois artigos", "travei no método", "abrir a Tabela 3", terca(13))
    e = ver(db, plano, terca(13))
    assert e["fechamento"]["travou"] == "travei no método" and e["cobrancas"] == []
    assert ver(db, plano, terca(7, dia=6))["primeiro_passo"] == "abrir a Tabela 3"
    for fora in ("2027-01-20", "2026-12-01", "ontem"):
        with pytest.raises(ValueError):
            rotina.fechar_dia(db, fora, agora=terca(13))


def test_concluir_mudar_criar_e_apagar_datas(db, plano):
    agora = terca(8)
    rotina.mudar_etapa(db, {"id": "crono-q1", "concluido": True}, agora, plano)
    datas = {e["id"]: e for e in ver(db, plano, agora)["datas"]}
    assert datas["crono-q1"]["concluido"] and datas["crono-q1"]["dataConclusao"] == "2027-01-05"

    aviso = rotina.mudar_etapa(db, {"id": "crono-q1", "concluido": False, "prazo": "2027-01-29"}, agora, plano)
    assert "Método" in aviso                                  # passou do começo da etapa seguinte
    with pytest.raises(ValueError, match="31/05/2027"):
        rotina.mudar_etapa(db, {"id": "crono-q2", "prazo": "2027-06-10"}, agora, plano)
    with pytest.raises(ValueError, match="fixa"):
        rotina.mudar_etapa(db, {"id": "crono-6", "prazo": "2027-05-30"}, agora, plano)
    with pytest.raises(ValueError):
        rotina.mudar_etapa(db, {"id": "crono-6", "excluir": True}, agora, plano)
    with pytest.raises(ValueError):
        rotina.mudar_etapa(db, {"id": "crono-nao-existe", "concluido": True}, agora, plano)

    rotina.mudar_etapa(db, {"nome": "E-mail ao orientador", "prazo": "2027-01-08"}, agora, plano)
    e = ver(db, plano, agora)
    nova = next(x for x in e["datas"] if x["nome"] == "E-mail ao orientador")
    assert nova["inicio"] == nova["prazo"] == "2027-01-08" and not nova["do_plano"]
    assert e["etapa"]["id"] == "crono-q1"                     # compromisso de um dia não toma o lugar da etapa
    assert f"prazo:{nova['id']}" in [c["chave"] for c in e["cobrancas"]]
    rotina.mudar_etapa(db, {"id": nova["id"], "excluir": True}, agora, plano)
    assert all(x["id"] != nova["id"] for x in ver(db, plano, agora)["datas"])


def test_site_e_tutor_juntam_datas_e_tempo_sem_somar_duas_vezes(db, plano):
    agora = terca(9)
    ms = int(agora.timestamp() * 1000)

    def sync(aparelho, foco=None, edicoes=None):
        return rotina.sincronizar(db, aparelho, foco or {}, edicoes or [], None, agora, plano)

    foco = {"2027-01-05": {"escrita": 600}, "2027-01-06": {"escrita": 999}, "bobagem": 1}
    assert sync("site-aaaa", foco)["foco"] == {}              # o próprio aparelho não volta para ele
    sync("site-aaaa", foco)
    assert sync("site-bbbb", {"2027-01-05": {"escrita": 300}})["foco"]["2027-01-05"]["escrita"] == 600
    assert ver(db, plano, agora)["foco"]["escrita"] == 900    # o dia de amanhã não entrou

    edicao = {"id": "crono-q2", "nome": "Método (site)", "cat": "artigo", "catNome": "Artigo", "inicio": "2027-01-25",
              "prazo": "2027-02-10", "obs": "", "concluido": False, "em": ms - 1000}

    def q2(r):
        return next(e for e in r["edicoes"] if e["id"] == "crono-q2")

    assert q2(sync("site-aaaa", edicoes=[edicao, {"id": "estragada"}]))["prazo"] == "2027-02-10"
    assert q2(sync("site-aaaa", edicoes=[{**edicao, "prazo": "2027-02-01", "em": ms - 5000}]))["prazo"] == "2027-02-10"
    adiantada = q2(sync("site-aaaa", edicoes=[{**edicao, "prazo": "2027-02-12", "em": ms + 10**9}]))
    assert adiantada["prazo"] == "2027-02-12" and adiantada["em"] == ms      # relógio adiantado é aparado

    r = sync("site-aaaa", edicoes=[{"id": "crono-q2", "excluida": True, "em": ms + 1}])
    assert {"id": "crono-q2", "em": ms + 1, "excluida": True} in r["edicoes"]
    assert all(e["id"] != "crono-q2" for e in ver(db, plano, agora)["datas"])
    with pytest.raises(ValueError):
        sync("x")


def test_mudanca_antiga_do_site_nao_desfaz_decisao_de_plano(db, plano):
    antiga = {"id": "crono-q2", "nome": "Método", "prazo": "2027-02-01", "concluido": True, "em": 1}
    r = rotina.sincronizar(db, "site-aaaa", {}, [antiga], None, terca(9), plano)
    q2 = next(e for e in r["edicoes"] if e["id"] == "crono-q2")
    assert q2["prazo"] == "2027-02-05" and q2["concluido"] is True


def test_bloco_comecado_no_site_passa_para_o_tutor(db, plano, tmp_path):
    agora = terca(8, 20)
    inicio = int((agora.timestamp() - 600) * 1000)
    r = rotina.sincronizar(db, "site-aaaa", {}, [], {"tipo": "escrita", "inicio": inicio}, agora, plano)
    assert r["assumiu"] and r["ativo"]["feitos"] == 600
    r = rotina.sincronizar(db, "site-aaaa", {}, [], {"tipo": "leitura", "inicio": inicio}, agora, plano)
    assert not r["assumiu"] and r["ativo"]["tipo"] == "escrita"
    vencido = {"tipo": "escrita", "inicio": int((agora.timestamp() - 7200) * 1000)}
    assert not rotina.sincronizar(tmp_path / "outro.db", "site-aaaa", {}, [], vencido, agora, plano)["assumiu"]


def test_dias_sem_palavra_nova_viram_cobranca(db, plano, tmp_path):
    arquivo = tmp_path / "cofre" / "Leitura" / "progresso_escrita.json"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_text(json.dumps({"2027-01-04": {"tese": 100}, "2027-01-07": {"tese": 100}}), encoding="utf-8")
    e = ver(db, plano, terca(8, dia=8), vault_dir=tmp_path / "cofre")
    assert e["palavras"]["parados"] == 4 and "palavras" in [c["chave"] for c in e["cobrancas"]]
    arquivo.write_text(json.dumps({"2027-01-04": {"tese": 100}, "2027-01-07": {"tese": 180}}), encoding="utf-8")
    e = ver(db, plano, terca(8, dia=8), vault_dir=tmp_path / "cofre")
    assert e["palavras"] == {"total": 180, "contado_em": "2027-01-07", "parados": 0, "semana": 180}
    assert "palavras" not in [c["chave"] for c in e["cobrancas"]]


def test_calendario_comeca_na_segunda_e_marca_as_datas(db, plano):
    c = rotina.calendario(db, "2027-01", terca(9), plano)
    assert c["semanas"][0][0]["dia"] == "2026-12-28" and all(len(s) == 7 for s in c["semanas"])
    dias = {d["dia"]: d for s in c["semanas"] for d in s}
    assert [(x["id"], x["tipo"]) for x in dias["2027-01-22"]["datas"]] == [("crono-q1", "prazo")]
    assert [(x["id"], x["tipo"]) for x in dias["2027-01-04"]["datas"]] == [("crono-q1", "inicio")]
    assert dias["2027-01-05"]["hoje"] and c["meta"] == 9 * 3600
    with pytest.raises(ValueError):
        rotina.calendario(db, "2027-13", terca(9), plano)


def test_o_modelo_recebe_o_plano_e_data_inventada_e_apontada(db, plano):
    contexto = rotina.contexto_para_o_tutor(ver(db, plano, terca(8, 15)))
    assert "31/05/2027" in contexto and "Capítulos 1 a 3" in contexto
    assert rotina.datas_fora_do_plano("Entregue até 22/01 e revise em 15/03.", contexto) == ["15/03"]
