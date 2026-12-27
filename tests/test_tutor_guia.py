"""Como escrever e como verificar: as perguntas vêm do Plano mestre; o relatório só aponta."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_ia"))
import checagens_texto  # noqa: E402
import tutor_guia as guia  # noqa: E402

PLANO_MESTRE = r"""# Plano mestre da tese

## Estrutura proposta

| Capítulo | Perguntas | Material | Situação |
|---|---|---|---|
| 1. Introdução | Qual é o problema? Por que importa? | [[Notas/Mapa\|Mapa]] | definido |
| 4. Método | Como você fez? | Protocolo | proposta |

## O ciclo de cada seção

1. **Perguntas.** Responda as perguntas.
2. **Rascunho.** Escreva **sem parar**.

## O que conta como plágio

| Situação | O que fazer |
|---|---|
| Copiar uma frase | Citar com aspas e página |

## Conferência antes de entregar

- [ ] Todas as citações conferidas

**Lacunas do acervo:** falta um estudo brasileiro.
"""
DATAS = [{"id": "crono-q1", "nome": "Capítulos 1 a 3", "inicio": "2027-01-04", "prazo": "2027-01-22", "concluido": False}]


def cofre(tmp_path):
    (tmp_path / "Notas").mkdir()
    (tmp_path / "Notas" / "Plano mestre da tese.md").write_text(PLANO_MESTRE, encoding="utf-8")
    return tmp_path


def test_perguntas_da_etapa_da_vez(tmp_path):
    g = guia.como_escrever(cofre(tmp_path), DATAS, "2027-01-05")
    assert g["agora"] and [c["numero"] for c in g["capitulos"]] == ["1"]
    capitulo = g["capitulos"][0]
    assert capitulo["perguntas"] == ["Qual é o problema?", "Por que importa?"]
    assert capitulo["material"] == "Mapa" and not capitulo["proposta"] and len(capitulo["paragrafo"]) == 5
    assert g["ciclo"] == [{"nome": "Perguntas", "texto": "Responda as perguntas."},
                          {"nome": "Rascunho", "texto": "Escreva sem parar."}]
    assert g["plagio"] == [{"situacao": "Copiar uma frase", "fazer": "Citar com aspas e página"}]
    assert g["conferir"] == ["Todas as citações conferidas"] and "estudo brasileiro" in g["lacunas"] and not g["aviso"]
    assert "Qual é o problema? Por que importa?" in guia.perguntas_em_texto(g)


def test_antes_da_etapa_mostra_a_proxima_e_sem_plano_avisa(tmp_path):
    antes = guia.como_escrever(cofre(tmp_path), DATAS, "2026-12-28")
    assert not antes["agora"] and antes["etapa"]["id"] == "crono-q1"
    vazio = guia.como_escrever(tmp_path / "sem-cofre", DATAS, "2027-01-05")
    assert vazio["capitulos"] == [] and "Plano mestre" in vazio["aviso"]
    assert guia.perguntas_em_texto(vazio) == ""


def test_fonte_marcada_para_nao_citar(tmp_path, monkeypatch):
    import tese_tools
    nota = '---\ncodigo: "30"\nano: 2026\ntitulo: "Estresse em gatos"\n---\n## Referência (ABNT)\n> QUEIROZ, A. Estresse. 2026.\n'
    (tmp_path / "30 Estresse.md").write_text(nota, encoding="utf-8")
    ficha = tmp_path / "fich"
    ficha.mkdir()
    (ficha / "30 — Fichamento.md").write_text("> **Uso recomendado:** não citar, nem usar a lista.", encoding="utf-8")
    monkeypatch.setattr(tese_tools, "FONTES_DIR", tmp_path)
    monkeypatch.setattr(tese_tools, "FICHAMENTOS_DIR", ficha)
    monkeypatch.setitem(tese_tools._CACHE_FONTES, "dados", None)
    fontes = tese_tools.carregar_fontes()
    achados = checagens_texto.checar_texto("O estresse sempre piora (Queiroz, 2026).\nTodos os gatos têm estresse.", fontes,
                                           buscar=lambda f: [{"codigo": "30", "titulo": "Estresse em gatos"}])
    assert achados["citacoes"][0]["situacao"] == "nao_citar"
    assert achados["sem_fonte"][0]["sugestoes"] == []
    linhas = {i["titulo"]: i["linhas"] for i in guia.verificar(achados, [], fontes)["itens"]}
    assert "não citar" in linhas["Citações"][0]


def test_relatorio_aponta_sem_reescrever():
    fontes = {"12": {"codigo": "12", "abnt": "SILVA, A. *Estudo*. 2020. DOI: 10.1234/abc.5.", "procedencia": "✔️",
                     "pdf_rel": "PDF/a.pdf"}}
    achados = checagens_texto.checar_texto("Houveram muitos casos de cistite em gatos. A literatura demonstra isso.", fontes)
    achados["citacoes"] = [{"codigo": "12", "linha": 1, "citacao": "Silva, 2020", "situacao": "confere", "detalhe": ""}]
    r = guia.verificar(achados, ["Aviso: texto oculto."], fontes)
    por_titulo = {i["titulo"]: i["linhas"] for i in r["itens"]}
    assert len(r["itens"]) == 6 and r["total"] == sum(map(len, por_titulo.values()))
    assert any("Houveram" in linha for linha in por_titulo["Português"])
    assert any("A literatura demonstra" in linha for linha in por_titulo["Afirmação sem fonte"])
    assert por_titulo["Integridade e dados pessoais"] == ["texto oculto."] and por_titulo["Citações"] == []
    assert r["fontes"] == [{"codigo": "12", "referencia": "SILVA, A. Estudo. 2020. DOI: 10.1234/abc.5.", "linhas": [1],
                            "confirmada": True, "pdf": "PDF/a.pdf", "doi": "10.1234/abc.5"}]
    assert all(("como" in f) != ("pedido" in f) for f in r["falta"])
    assert all("Não reescreva" in f["pedido"] for f in r["falta"] if "pedido" in f)
