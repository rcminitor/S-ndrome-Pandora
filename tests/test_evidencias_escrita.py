import sys
from pathlib import Path
from uuid import uuid4

from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel_local"))

from cofre import Cofre
from evidencias_escrita import rotas


def test_vinculo_no_cofre_com_retentativa_e_edicao_externa(tmp_path):
    fontes = tmp_path / "Fontes"
    fontes.mkdir()
    (fontes / "N12 Fonte de exemplo.md").write_text('---\ncodigo: "N12"\ntitulo: "Exemplo"\n---\n', encoding="utf-8")
    app = Flask(__name__)
    app.register_blueprint(rotas(Cofre(tmp_path, tmp_path / "Leitura")))
    cliente = app.test_client()
    url = "/api/escrita/evidencia"
    dados = dict(id=str(uuid4()), codigo="N12", destino="Artigo 3", secao="Métodos", manuscrito="US",
                 afirmacao="Achado de teste", local="p. 4", limite="Limitação de teste")
    assert cliente.post(url, json={**dados, "codigo":"desconhecido"}).status_code == 400
    salvo = cliente.post(url, json=dados).get_json()
    nota = tmp_path / salvo["nota"]
    assert nota.is_relative_to(tmp_path / "Notas" / "Caderno de escrita")
    texto = nota.read_text(encoding="utf-8")
    assert "[[Fontes/N12 Fonte de exemplo]]" in texto and "p. 4" in texto
    pasta = tmp_path / "Notas" / "Caderno de escrita" / "Artigo 3"
    secao, = pasta.glob("*.md")
    assert f"[[{secao.relative_to(tmp_path).with_suffix('').as_posix()}]]" in texto
    assert cliente.post(url, json=dados).get_json() == salvo
    dados.update(secao="Discussão", versao=salvo["versao"])
    editado = cliente.post(url, json=dados).get_json()
    assert editado["nota"] == salvo["nota"]
    assert "Discussão" in nota.read_text(encoding="utf-8")
    assert len(list(nota.parent.glob("*.md"))) == 1
    nota.write_text("Edição do aluno", encoding="utf-8")
    assert cliente.post(url, json=dados).status_code == 409
    assert nota.read_text(encoding="utf-8") == "Edição do aluno"
