"""A aba Hoje e o "Verificar tudo": arquivos, botões ligados e rotas, com banco e cofre temporários.
Nada abre porta nem chama o modelo."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
ESTATICO = RAIZ / "painel_ia" / "static"
sys.path.insert(0, str(RAIZ / "painel_ia"))

PAGINA = (ESTATICO / "index.html").read_text(encoding="utf-8")
SCRIPTS = {n: (ESTATICO / f"{n}.js").read_text(encoding="utf-8") for n in ("som", "hoje", "verificar", "sw")}
SITE = {"Origin": "https://rcminitor.github.io"}


def test_arquivos_da_pagina_existem_e_o_javascript_abre():
    pedidos = set(re.findall(r'(?:src|href)="/static/([^"?]+)', PAGINA))
    assert {"som.js", "hoje.js", "verificar.js", "hoje.css", "manifest.json", "icone-180.png"} <= pedidos
    manifesto = json.loads((ESTATICO / "manifest.json").read_text(encoding="utf-8"))
    pedidos |= {i["src"].removeprefix("/static/") for i in manifesto["icons"]}
    assert [n for n in pedidos if not (ESTATICO / n).is_file()] == []
    for nome in SCRIPTS:
        r = subprocess.run(["node", "--check", str(ESTATICO / f"{nome}.js")], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr


def test_todo_botao_tem_acao_e_todo_lugar_que_o_codigo_usa_existe():
    hoje, tudo = SCRIPTS["hoje"], SCRIPTS["hoje"] + SCRIPTS["verificar"]
    mapa = hoje[hoje.index("const ACOES = {"):hoje.index("$('aba-hoje').addEventListener")]
    definidas = set(re.findall(r"^\s{4}'?([a-z][a-z-]*)'?:", mapa, re.M))
    do_servidor = set(re.findall(r'_acao\("(\w+)"', (RAIZ / "painel_ia" / "tutor_rotina.py").read_text(encoding="utf-8")))
    pedidas = set(re.findall(r'data-acao="([a-z-]+)"', PAGINA + tudo)) | do_servidor
    assert pedidas <= definidas, pedidas - definidas
    ids = re.findall(r'\bid="([^"]+)"', PAGINA)
    assert len(ids) == len(set(ids))
    usados = set(re.findall(r"\$\('([A-Za-z][\w-]*)'\)", tudo))
    assert usados <= set(ids) | set(re.findall(r'id="([A-Za-z][\w-]*)"', tudo)), usados - set(ids)


def test_a_aba_hoje_abre_primeiro_e_meu_plano_e_um_modo():
    assert re.search(r'<section id="aba-hoje" class="tab-pane active">', PAGINA)
    assert PAGINA.count('class="tab-pane active"') == 1 and PAGINA.count('class="tab-btn active"') == 1
    assert '<option value="plano">' in PAGINA and 'data-modo="plano"' in PAGINA


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    import api
    from fastapi.testclient import TestClient

    monkeypatch.setattr(api, "ROTINA_DB_PATH", tmp_path / "rotina.db")
    monkeypatch.setattr(api, "SESSOES_DB_PATH", tmp_path / "sessoes.db")
    monkeypatch.setattr(api, "VAULT_DIR", tmp_path)
    monkeypatch.setattr(api, "FICHAMENTOS_DIR", tmp_path / "Fichamentos")
    monkeypatch.setattr(api, "carregar_fontes", lambda *a, **k: {})
    c = TestClient(api.app, base_url="http://127.0.0.1:8000")
    c.api = api
    return c


def test_a_pagina_e_os_arquivos_sao_entregues_sem_cache(cliente):
    for caminho in ("/", "/static/hoje.js", "/static/sw.js", "/static/manifest.json"):
        r = cliente.get(caminho)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", caminho
    assert cliente.get("/static/sw.js").headers["service-worker-allowed"] == "/"
    assert cliente.get("/favicon.ico").status_code == 200


def test_o_dia_o_foco_as_datas_e_o_calendario(cliente):
    d = cliente.get("/tutor/hoje").json()
    assert d["qualificacao"]["data"] == "2027-05-31" and d["faca_agora"]["titulo"]
    assert cliente.post("/tutor/foco/comecar", json={"tipo": "escrita"}).json()["ativo"]["tipo"] == "escrita"
    assert cliente.post("/tutor/foco/parar", json={}).json()["aviso"].startswith("Menos de um minuto")
    assert cliente.post("/tutor/dia/fechar", json={"feito": "li"}).json()["fechamento"]["feito"] == "li"
    assert cliente.post("/tutor/dia/folga", json={"folga": True}).json()["folga"] is True
    r = cliente.post("/tutor/etapa", json={"nome": "Reunião", "prazo": d["dia"], "inicio": "", "obs": ""}).json()
    assert any(e["nome"] == "Reunião" for e in r["datas"])
    r = cliente.post("/tutor/etapa", json={"id": "crono-6", "prazo": "2027-06-30"})
    assert r.status_code == 400 and "fixa" in r.json()["detail"]
    assert cliente.get("/tutor/calendario", params={"mes": d["dia"][:7]}).json()["semanas"]
    assert cliente.get("/tutor/calendario", params={"mes": "2027-13"}).status_code == 400
    assert "Plano mestre" in cliente.get("/tutor/como-escrever").json()["aviso"]


def test_so_o_site_dele_sincroniza(cliente):
    corpo = {"aparelho": "site-teste", "foco": {}, "edicoes": [], "ativo": None}
    assert cliente.post("/tutor/sincronizar", json=corpo, headers={"Origin": "https://site-qualquer.example"}).status_code == 403
    r = cliente.post("/tutor/sincronizar", json=corpo, headers=SITE)
    assert r.status_code == 200 and r.json()["ativo"] is None
    assert r.headers["access-control-allow-origin"] == SITE["Origin"]


def test_verificar_tudo_aponta_no_texto_dele(cliente):
    r = cliente.post("/tese/verificar-tudo", json={"texto": "Houveram muitos casos.", "usar_busca": False}).json()
    assert r["total"] >= 1 and len(r["itens"]) == 6 and r["falta"]
    assert cliente.post("/tese/verificar-tudo", json={"texto": "  "}).status_code == 400


def test_meu_plano_leva_o_cronograma_ao_modelo_sem_artigos(cliente):
    api = cliente.api
    prep = api._preparar_chamada_tutor(api.PreBancaReq(rascunho="O que eu faço agora?", modo="plano"))
    assert prep["modo"] == "plano" and prep["evidencias_usadas"] == []
    assert "31/05/2027" in prep["prompt_usuario"] and "Onde você está" in prep["prompt_usuario"]
    faca = cliente.get("/tutor/hoje").json()["faca_agora"]
    assert prep["abertura"].startswith(f"1. **O que fazer agora**\n{faca['titulo']}.")   # hora vem do código, não do modelo
    avisos = []
    api._conferir_resposta(prep, prep["prompt_usuario"], "Entregue tudo até 15/03.", avisos)
    assert avisos and "15/03" in avisos[0]


def test_devolutiva_avisa_citacao_inventada_e_tira_frase_pronta(cliente):
    """Caso real de 01/01/2027: o modelo sugeriu uma frase com “Silva et al. (2020)”, que ninguém citou."""
    api = cliente.api
    prep = {"modo": "revisao", "rascunho": "Muitos autores concordam (LIMA, 2019).", "resposta_aluno": "", "prompt_sistema": "", "contexto_plano": ""}
    avisos = []
    resposta = api._conferir_resposta(
        prep, prep["rascunho"],
        '5. **Orientações para melhorar**\nLima (2019) basta? Use "Vários estudos, como o de Silva et al. (2020), apontam essa relação".', avisos)
    assert "Vários estudos" not in resposta and "frase pronta retirada" in resposta
    assert any("Silva (2020)" in a and "Lima" not in a for a in avisos) and any("Retirei 1" in a for a in avisos)


def test_pedido_de_texto_continua_recusado_no_plano():
    import tutor_prompt
    _, _, avisos = tutor_prompt.montar_prompt_pre_banca("Escreva a introdução para mim", modo="plano",
                                                        contexto_plano="- Qualificação: 31/05/2027.")
    assert avisos
    for pergunta in ("O que eu faço agora?", "Estou atrasado. Como recupero sem virar a noite?",
                     "O que vem depois desta etapa?"):
        assert tutor_prompt.montar_prompt_pre_banca(pergunta, modo="plano", contexto_plano="- x")[2] == [], pergunta
