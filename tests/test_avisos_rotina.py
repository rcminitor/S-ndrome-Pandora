"""Avisos da rotina: mesmos horários e período do painel, e um ROTINA_JSON ruim não derruba o envio."""
import re
import sys
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "agente-rotina"))
import avisar  # noqa: E402


def test_blocos_e_periodo_iguais_aos_do_painel():
    js = (RAIZ / "painel.js").read_text(encoding="utf-8")
    rotina = js[js.index("const ROTINA_DIA"):js.index("const META_FOCO")]
    painel = re.findall(r"\['(\d\d:\d\d)', '(\d\d:\d\d)', '(escrita|leitura)', '\w+ (\d)", rotina)
    assert painel == [(i, f, t, str(n)) for i, f, t, n in avisar.BLOCOS]
    assert re.search(r"ROTINA_INICIO = '([\d-]+)', ROTINA_FIM = '([\d-]+)'", js).groups() == (
        avisar.ROTINA_INICIO.isoformat(), avisar.ROTINA_FIM.isoformat())


def test_horarios_do_readme_iguais_aos_enviados():
    texto = (RAIZ / "agente-rotina" / "README.md").read_text(encoding="utf-8")
    assert re.findall(r"^\| (\d\d:\d\d)", texto, re.M) == [hora for hora, _ in avisar.lembretes_diarios()]


def test_domingo_e_fora_do_periodo_nao_enviam():
    assert avisar.dia_de_rotina(date(2026, 12, 26)) and avisar.dia_de_rotina(date(2027, 5, 28))
    assert not any(map(avisar.dia_de_rotina, (date(2026, 12, 27), date(2026, 12, 19), date(2027, 5, 29), date(2027, 5, 31))))
    enviados = []
    with patch.object(avisar, "canais", lambda cfg: ["email"]), patch.object(avisar, "enviar_canal", lambda c, cfg, t: enviados.append(t)):
        avisar.executar_diario({}, datetime(2026, 12, 27, 13, 31), {}, lambda e: None)
        assert not enviados
        avisar.executar_diario({}, datetime(2026, 12, 28, 13, 31), {}, lambda e: None)
    assert len(enviados) == 1 and enviados[0].startswith("13:30–15:00: escrita, bloco 3")


def test_rotina_json_cortado_ou_ausente_usa_o_fuso_padrao(tmp_path, monkeypatch):
    monkeypatch.setattr(avisar, "AQUI", tmp_path)
    monkeypatch.setattr(avisar, "log", lambda *a: None)
    for valor, esperado in (('{"fuso": "America/For', {}), ("", {}), ("[]", {}), ('{"fuso": "UTC"}', {"fuso": "UTC"})):
        monkeypatch.setenv("ROTINA_JSON", valor)
        assert avisar.carregar_rotina() == esperado
