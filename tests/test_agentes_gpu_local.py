"""Agentes no modelo local (Ollama): tudo passa pelo porteiro da GPU e nada é cortado em silêncio.

Não chama o Ollama nem a placa: as respostas são simuladas.
"""
import contextlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytest.importorskip("requests")
pytest.importorskip("psutil")
pytest.importorskip("dotenv")
RAIZ = Path(__file__).resolve().parents[1]
for pasta in ("painel_ia", "agentes_crewai", "scripts_gpu"):
    sys.path.insert(0, str(RAIZ / pasta))

import atualizar_memoria_gpu as memoria  # noqa: E402
import ia  # noqa: E402
import porteiro_gpu as pg  # noqa: E402
from pydantic import BaseModel  # noqa: E402

LOCAL = {"MODELO_BARATO": "ollama_chat/qwen3:14b", "MODELO_TUTOR": "ollama_chat/qwen3:14b"}
NUVEM = {"MODELO_BARATO": "anthropic/claude-haiku", "MODELO_TUTOR": "anthropic/claude-sonnet"}


class Selecao(BaseModel):
    ids: list[int]


class Ollama:
    """Responde a /api/chat na ordem dada e guarda os pedidos e as reservas da placa."""

    def __init__(self, *respostas, lidos=100, motivo="stop"):
        self.respostas, self.lidos, self.motivo = list(respostas), lidos, motivo
        self.pedidos, self.reservas, self.na_vez = [], [], False

    def post(self, url, json=None, timeout=None):
        assert self.na_vez, "chamou o modelo sem reservar a placa"
        self.pedidos.append(json)
        texto = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        texto = texto(json) if callable(texto) else texto
        return SimpleNamespace(status_code=200, text="", json=lambda: {
            "message": {"content": texto}, "prompt_eval_count": self.lidos, "eval_count": 10, "done_reason": self.motivo})

    @contextlib.contextmanager
    def reservar(self, nome, classe=pg.GRANDE, espera_s=None, modelo=""):
        self.reservas.append((nome, modelo))
        self.na_vez = True
        try:
            yield
        finally:
            self.na_vez = False


@contextlib.contextmanager
def simulado(servidor):
    with patch.object(pg, "reservar", servidor.reservar), patch("requests.post", servidor.post), \
            patch.dict(ia.ESTADO, reserva=False):
        yield servidor


# ---------------------------------------------------------------- JSON pedido ao modelo local
def test_json_local_manda_o_esquema_e_o_contexto_do_tutor():
    import tutor_prompt
    with simulado(Ollama('{"ids": [1, 2]}')) as s:
        obj, tokens = ia.pedir_json(LOCAL, "barato", 1200, "regras", "pedido", Selecao)
    corpo = s.pedidos[0]
    assert obj.ids == [1, 2] and tokens == 110
    assert corpo["format"] == Selecao.model_json_schema()
    assert corpo["think"] is False and corpo["truncate"] is False
    assert corpo["options"]["num_ctx"] == tutor_prompt.NUM_CTX      # contexto igual: o modelo não é recarregado
    assert s.reservas == [("leitura do agente (triagem/cartões)", "qwen3:14b")]


def test_json_ruim_tenta_de_novo_na_gpu_antes_da_reserva_paga():
    cfg = {**LOCAL, "RESERVA_API_KEY": "sk-ant-teste"}
    with simulado(Ollama('{"ids": [1,', '{"ids": [3]}')) as s:
        obj, tokens = ia.com_reserva(cfg, lambda: ia.pedir_json(cfg, "barato", 1200, "r", "p", Selecao))
        assert not ia.usando_reserva()
    assert obj.ids == [3] and tokens == 220
    assert [p["options"]["num_predict"] for p in s.pedidos] == [1200, 2400]


def test_json_ruim_duas_vezes_da_erro_claro():
    with simulado(Ollama("não sei")) as s, pytest.raises(ValueError, match="não devolveu JSON"):
        ia.pedir_json(LOCAL, "barato", 1200, "r", "p", Selecao)
    assert len(s.pedidos) == 2


def test_pedido_cortado_pelo_ollama_e_percebido():
    with simulado(Ollama('{"ids": [1]}', lidos=ia.NUM_CTX_LOCAL // 2 + 2)), pytest.raises(ValueError, match="cortou"):
        ia.pedir_json(LOCAL, "barato", 1200, "r", "p", Selecao)


# ---------------------------------------------------------------- conversa (orientador)
def test_conversa_longa_perde_as_trocas_antigas_e_nunca_as_regras():
    msgs = [{"role": "system", "content": "NUNCA INVENTE" + "x" * 20000}]
    msgs += [{"role": "user", "content": f"troca {i} " + "y" * 4000} for i in range(8)]
    with simulado(Ollama("resposta")) as s:
        texto, _ = ia.conversar(LOCAL, "orientador", 700, msgs, 0.4)
    enviadas = s.pedidos[0]["messages"]
    assert texto == "resposta" and "format" not in s.pedidos[0]
    assert enviadas[0]["content"].startswith("NUNCA INVENTE")
    assert enviadas[-1]["content"].startswith("troca 7") and len(enviadas) < len(msgs)


def test_pedido_que_nao_cabe_nem_sozinho_da_erro():
    with simulado(Ollama("x")) as s, pytest.raises(ValueError, match="não cabe"):
        ia.conversar(LOCAL, "orientador", 700, [{"role": "system", "content": "r"},
                                                {"role": "user", "content": "z" * 60000}], 0.4)
    assert not s.pedidos


def test_estimativa_de_tamanho_deixa_folga_com_o_que_a_placa_mediu():
    medido = 2.89       # caracteres por token no qwen3:14b, RTX 5060 Ti (26/12/2026)
    for saida in (ia.SAIDA_CONVERSA_LOCAL, 2400):
        with patch.dict(ia.ESTADO, reserva=False):
            tokens = ia.limite_de_entrada(LOCAL, "barato", saida) / medido
        assert tokens + saida <= ia.NUM_CTX_LOCAL - ia.FOLGA_CTX / 2


# ---------------------------------------------------------------- equipe de estudo
def test_equipe_local_roda_os_tres_passos_na_vez_da_placa():
    import estudo_crew as E
    cartoes = '{"cards": [{"pergunta": "P?", "resposta": "R", "fonte": "[50]"}]}'
    with simulado(Ollama("explicação [50]", cartoes, '{"pendencias": []}')) as s, patch.dict(E.CFG, LOCAL):
        res = E.rodar("eixo HHA", "[50] cartão")
    assert res["explicacao"] == "explicação [50]" and res["revisao"] == "Sem problemas."
    assert res["cards"] == [{"pergunta": "P?", "resposta": "R", "fonte": "[50]"}]
    assert len(s.reservas) == 3 and {m for _, m in s.reservas} == {"qwen3:14b"}
    assert {p["options"]["num_ctx"] for p in s.pedidos} == {ia.NUM_CTX_LOCAL}
    assert all("NÃO CONFIRMADO" in p["messages"][0]["content"] for p in s.pedidos)      # a regra da tese vai em todos


TRECHO_51 = (
    "[51] sinais do trato urinário inferior (LUTS). FIC e FUS. "
    'No grupo Banfield, "cystitis" estava entre os diagnósticos mais comuns '
    'e era o distúrbio urinário mais comum.'
)


@pytest.mark.parametrize("rascunho", [
    "cistite idiopática felina (FIC)",
    "FUS (urólise felina)",
    "distúrbios do trato urinário inferior (LUTS)",
])
def test_tutor_corrige_siglas_antes_de_entregar_ao_examinador(rascunho):
    import estudo_crew as E
    correto = "FIC e FUS. A fonte descreve sinais do trato urinário inferior (LUTS)."
    cartoes = '{"cards": [{"pergunta": "Qual era o grupo?", "resposta": "Banfield", "fonte": "[51]"}]}'
    with simulado(Ollama(rascunho, correto, cartoes, '{"pendencias": []}')) as s, patch.dict(E.CFG, LOCAL):
        resultado = E.rodar("Síndrome de Pandora", TRECHO_51)
    assert resultado["explicacao"] == correto
    assert len(s.pedidos) == 4
    pedido_examinador = s.pedidos[2]["messages"][-1]["content"]
    assert correto in pedido_examinador and rascunho not in pedido_examinador


@pytest.mark.parametrize(("item", "texto", "esperado"), [
    ("explicacao", "A FIC é o diagnóstico mais comum em clínicas veterinárias.", "Generalização sem apoio"),
    ("resposta", "O diagnóstico mais comum em clínicas é a FIC.", "Generalização sem apoio"),
    ("pergunta", "Por que a FIC é um diagnóstico comum?", "Generalização sem apoio"),
    ("resposta", "distúrbios do trato urinário inferior (LUTS)", "troca «sinais» por «distúrbios»"),
    ("pergunta", "Qual a relação com urólise felina (FUS)?", "NÃO CONFIRMADO"),
    ("explicacao", "sinais do trato urinário inferior (LUTS). FIC e FUS.", None),
    ("explicacao", "No grupo Banfield, cystitis estava entre os diagnósticos mais comuns.", None),
    ("resposta", "A FIC não é o diagnóstico mais comum em clínicas.", None),
])
def test_parecer_confere_o_texto_contra_o_trecho(item, texto, esperado):
    import estudo_crew as E
    card = {"pergunta": "Qual foi o achado?", "resposta": "Ver fonte.", "fonte": "[51]"}
    resultado = {"explicacao": "", "cards": [card], "revisao": "Sem problemas."}
    if item == "explicacao":
        resultado[item] = texto
    else:
        card[item] = texto
    E.conferir_expansoes(TRECHO_51, resultado)
    if esperado is None:
        assert resultado["revisao"] == "Sem problemas."
    else:
        assert esperado in resultado["revisao"]
        assert "Sem problemas" not in resultado["revisao"]


@pytest.mark.parametrize("inventado", ["FIC significa cistite idiopática felina", "FUS significa urólise felina"])
def test_parecer_nao_publica_definicao_inventada_pelo_revisor(inventado):
    import estudo_crew as E
    parecer = E.Parecer(pendencias=[E.Pendencia(trecho=inventado, motivo="expansão sem apoio")])
    publicado = E.formatar_parecer(parecer, "O artigo menciona FIC e FUS.", [])
    assert inventado not in publicado
    assert "Requer conferência" in publicado


def test_modelo_local_nunca_vai_pelo_crewai():
    with patch.dict(ia.ESTADO, reserva=False), patch.dict(sys.modules, crewai=SimpleNamespace(LLM=dict)):
        with pytest.raises(ValueError, match="não passa pelo CrewAI"):
            ia.criar_llm(LOCAL, "forte", 900)
        assert ia.criar_llm(NUVEM, "forte", 900)["model"] == "anthropic/claude-sonnet"


# ---------------------------------------------------------------- porteiro
def _rede(carregados=(), instalados=()):
    def get(url, timeout=None):
        lista = carregados if url.endswith("/api/ps") else instalados
        return SimpleNamespace(json=lambda: {"models": list(lista)})
    return patch.object(pg.requests, "get", get)


def test_modelo_grande_demais_e_recusado_na_hora(tmp_path):
    with _rede(instalados=[{"name": "gpt-oss-pandora:20b", "size": 13_800_000_000}]):
        classe = pg.classe_do_modelo("gpt-oss-pandora:20b")
    assert classe[1] > pg.ORCAMENTO_MB
    with patch.object(pg, "DIR", tmp_path), pytest.raises(pg.GpuOcupada, match="orçamento"):
        with pg.reservar("equipe", classe, modelo="gpt-oss-pandora:20b"):
            pass


def test_outro_modelo_na_placa_nao_conta_como_ja_carregado():
    with _rede(carregados=[{"name": "qwen3:14b"}]), patch.object(pg.gs, "verificar_memoria"), \
            patch.object(pg.gs, "ler", return_value=(11500, 50)):
        assert pg._motivo_recusa("grande", 10500, []) is None                            # o próprio qwen3: já está lá
        assert "sem folga" in pg._motivo_recusa("grande", 8500, [], "qwen3.5:9b")        # outro: precisa caber


# ---------------------------------------------------------------- triagem do leitor
def test_triagem_de_artigo_longo_cobre_todos_os_trechos(tmp_path):
    pytest.importorskip("pymupdf")
    import re
    import leitor_artigos as L
    cands = [L.Trecho(id=i, pagina=1, texto="t" * 350) for i in range(1, 251)]

    def todos(corpo):       # o modelo escolhe tudo o que viu e ainda inventa um id
        vistos = [int(n) for n in re.findall(r"^(\d+): ", corpo["messages"][1]["content"], re.M)]
        return json.dumps({"ids": vistos + [9999]})

    with simulado(Ollama(todos)) as s, patch.object(L, "CACHE", tmp_path), patch.dict(L.CFG, LOCAL):
        ids, _ = L.triagem_ia(cands)
    assert ids == set(range(1, 251))
    assert len(s.pedidos) > 1


# ---------------------------------------------------------------- resumo de memória
def test_resumo_de_memoria_le_o_log_inteiro():
    log = "".join(f"linha {i} do registro\n" for i in range(2600))
    partes = memoria.dividir(log)
    assert "".join(partes) == log and len(partes) > 1
    maior = max(len(p) for p in partes) + len(memoria.PROMPT)
    assert maior / 3 + memoria.NUM_PREDICT < memoria.NUM_CTX
    with patch.object(memoria, "chamar_ollama", side_effect=lambda t, m: f"{len(t)}") as chamar:
        assert memoria.resumir(log, "qwen3:14b").count("### Parte") == len(partes) == chamar.call_count
        assert memoria.resumir("curto", "qwen3:14b") == "5"
