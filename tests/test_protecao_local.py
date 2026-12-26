"""Outros sites não leem nem comandam os painéis locais, e salvar nunca apaga texto alheio.
Nada abre porta nem toca no cofre: as rotas rodam num Flask de teste, em pasta temporária."""
import ast
import hashlib
import importlib.util
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from flask import Flask, abort, jsonify, request

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_local"))
from acesso_remoto import endereco_remoto, origens_remotas  # noqa: E402
from falhas import vigiar  # noqa: E402

CELULAR = "meu-pc.minha-rede.ts.net"
ESTRANHO = {"Origin": "https://site-qualquer.example"}
SITE = {"Origin": "https://rcminitor.github.io"}
FUNCOES = {"recusar_estranhos", "permitir_site", "secao_path", "versao_de", "ler_secao", "salvar_secao", "salvar_fichamento",
           "pelo_celular", "desligar", "desligar_ia_local"}


def painel_de_teste(pasta: Path, remoto: str = ""):
    """As rotas verdadeiras de servidor.py, sem importar o módulo (importar inicia rotinas e escreve no cofre)."""
    arvore = ast.parse((RAIZ / "painel_local/servidor.py").read_text(encoding="utf-8"))
    corpo = [n for n in arvore.body
             if (isinstance(n, ast.FunctionDef) and n.name in FUNCOES)
             or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in {"PORTA", "ORIGENS", "TRAVA_SECAO"})]
    app = Flask("teste", static_folder=None)
    ns = dict(app=app, request=request, jsonify=jsonify, abort=abort, Path=Path, hashlib=hashlib, threading=threading,
              TESE=pasta, COFRE=pasta, RAIZ=pasta, BASE=pasta, codigos_ativos=lambda *a: {"14", "200"},
              REMOTO=remoto, origens_remotas=origens_remotas, _encerrar_porta=Mock(return_value=True),
              PROG=Mock(), REG=Mock(), FICH=Mock(), atualizar_fila=Mock(), vigiar=vigiar)
    exec(compile(ast.Module(body=corpo, type_ignores=[]), "servidor_isolado", "exec"), ns)
    return app.test_client()


class ComPasta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.c = painel_de_teste(self.pasta)

    def secao(self, headers=None, **dados):
        return self.c.post("/api/secao", json=dados, headers={"Host": "127.0.0.1:8765", **(headers or {})})


class OrigemPainelDeEstudo(ComPasta):
    def test_outro_site_nao_grava(self):
        for origem in ("https://site-qualquer.example", "null", "https://rcminitor.github.io.example", "http://127.0.0.1:9999"):
            r = self.secao({"Origin": origem}, nome="Invasao", texto="x")
            self.assertEqual(r.status_code, 403, origem)
        self.assertEqual(list(self.pasta.iterdir()), [])

    def test_site_publicado_o_proprio_painel_e_os_bat_gravam(self):
        for i, h in enumerate((SITE, {"Origin": "http://127.0.0.1:8765"}, {"Origin": "http://localhost:8765"}, {})):
            self.assertEqual(self.secao(h, nome=f"Secao {i}", texto="x").status_code, 200, h)

    def test_painel_em_outra_porta_aceita_a_propria_pagina(self):
        h = {"Host": "127.0.0.1:18765", "Origin": "http://127.0.0.1:18765"}
        self.assertEqual(self.secao(h, nome="Porta de teste", texto="x").status_code, 200)

    def test_dominio_alheio_apontado_para_o_pc_nao_le(self):
        r = self.c.get("/api/secao?nome=Qualquer", headers={"Host": "site-qualquer.example:8765"})
        self.assertEqual(r.status_code, 403)

    def test_leitura_por_outro_site_nao_ganha_liberacao(self):
        r = self.c.get("/api/secao?nome=Qualquer", headers={"Host": "127.0.0.1:8765", **ESTRANHO})
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)


class CelularPeloTailscale(ComPasta):
    def setUp(self):
        super().setUp()
        self.c = painel_de_teste(self.pasta, CELULAR)

    def test_celular_le_e_grava(self):
        self.assertEqual(self.c.get("/api/secao?nome=Qualquer", headers={"Host": CELULAR}).status_code != 403, True)
        r = self.secao({"Host": CELULAR, "Origin": f"https://{CELULAR}"}, nome="Do celular", texto="x")
        self.assertEqual(r.status_code, 200)

    def test_outro_endereco_continua_recusado(self):
        for host in ("outro-pc.minha-rede.ts.net", f"{CELULAR}.example", "site-qualquer.example", ""):
            self.assertEqual(self.c.get("/api/secao?nome=Q", headers={"Host": host}).status_code, 403, host)
        r = self.secao({"Host": CELULAR, **ESTRANHO}, nome="Invasao", texto="x")
        self.assertEqual(r.status_code, 403)

    def test_desligar_so_no_computador(self):
        for rota in ("/api/desligar", "/api/desligar-ia-local"):
            self.assertEqual(self.c.post(rota, headers={"Host": CELULAR}).status_code, 403, rota)
        self.assertEqual(self.c.post("/api/desligar-ia-local", headers={"Host": "127.0.0.1:8765"}).status_code, 200)

    def test_sem_configuracao_o_endereco_do_tailscale_nao_entra(self):
        self.assertEqual(painel_de_teste(self.pasta).get("/api/secao?nome=Q", headers={"Host": CELULAR}).status_code, 403)

    def test_arquivo_so_aceita_nome_completo_do_tailscale(self):
        arq = self.pasta / "endereco.txt"
        self.assertEqual(endereco_remoto(arq), "")
        for ruim in ("", "*", "*.ts.net", "ts.net", "minha-rede.ts.net", "site.example", f"https://{CELULAR}", f"{CELULAR}\nsite.example"):
            arq.write_text(ruim, encoding="utf-8")
            self.assertEqual(endereco_remoto(arq), "", ruim)
        arq.write_text(f"\ufeff{CELULAR.upper()}\r\n", encoding="utf-8")
        self.assertEqual(endereco_remoto(arq), CELULAR)
        self.assertEqual(origens_remotas(""), [])


class SalvarSecao(ComPasta):
    def abrir(self, nome):
        return self.c.get("/api/secao", query_string={"nome": nome}, headers={"Host": "127.0.0.1:8765"}).get_json()

    def test_nao_apaga_o_que_mudou_no_obsidian(self):
        arq = self.pasta / "01 Introducao.md"
        arq.write_text("primeira versão", encoding="utf-8")
        aberta = self.abrir("01 Introducao")
        arq.write_text("parágrafo novo escrito no Obsidian", encoding="utf-8")
        r = self.secao(nome="01 Introducao", texto="edição do painel", versao=aberta["versao"])
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.get_json()["conflito"])
        self.assertEqual(arq.read_text(encoding="utf-8"), "parágrafo novo escrito no Obsidian")

    def test_pagina_antiga_sem_versao_nao_sobrescreve(self):
        arq = self.pasta / "Metodo.md"
        arq.write_text("texto", encoding="utf-8")
        self.assertEqual(self.secao(nome="Metodo", texto="outro").status_code, 409)
        self.assertEqual(arq.read_text(encoding="utf-8"), "texto")

    def test_salvar_varias_vezes_seguidas(self):
        versao = self.secao(nome="Nova", texto="", criar=True).get_json()["versao"]
        for texto in ("um\ndois", "um\ndois\ntrês ção", ""):
            r = self.secao(nome="Nova", texto=texto, versao=versao)
            self.assertEqual(r.status_code, 200)
            versao = r.get_json()["versao"]
            self.assertEqual(self.abrir("Nova"), {"nome": "Nova", "texto": texto, "versao": versao})
        self.assertEqual([p.name for p in self.pasta.iterdir()], ["Nova.md"])      # nenhum temporário esquecido


class CriarFichamento(ComPasta):
    def setUp(self):
        super().setUp()
        self.fich = self.pasta / "Fichamentos"
        self.fich.mkdir()

    def enviar(self, **dados):
        return self.c.post("/api/fichamento", json=dados, headers={"Host": "127.0.0.1:8765"})

    def test_nunca_substitui_fichamento_existente(self):
        nota = self.fich / "14 — Fichamento — Meow.md"
        nota.write_text("---\ncodigo: \"14\"\n---\n\ncorpo", encoding="utf-8")
        for arquivo in (nota.name, "14 — Outro nome.md", ""):
            self.assertEqual(self.enviar(codigo="14", arquivo=arquivo, texto="sem cabeçalho").status_code, 409)
        self.assertIn("codigo", nota.read_text(encoding="utf-8"))
        self.assertEqual(len(list(self.fich.iterdir())), 1)

    def test_nao_grava_fora_da_pasta(self):
        for arquivo in ("../fora.md", "200 /../../fora.md", "200 \\..\\..\\fora.md", "C:/fora.md", "fora.md", "200 x:y.md"):
            self.assertEqual(self.enviar(codigo="200", arquivo=arquivo, texto="x").status_code, 400, arquivo)
        self.assertEqual([p.name for p in self.pasta.rglob("*")], ["Fichamentos"])

    def test_cria_fichamento_novo(self):
        r = self.enviar(codigo="200", arquivo="200 — Fichamento — Novo.md", texto="corpo")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((self.fich / "200 — Fichamento — Novo.md").read_text(encoding="utf-8"), "corpo")


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("fastapi", "httpx", "numpy", "requests")),
                     "o Painel IA não é instalado no GitHub")
class OrigemPainelIA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(RAIZ / "painel_ia"))
        import api
        from fastapi.testclient import TestClient
        cls.api = api
        cls.c = TestClient(api.app, base_url="http://127.0.0.1:8000")

    def test_outro_site_nao_comanda_a_ia(self):
        for origem in ("https://site-qualquer.example", "null"):
            r = self.c.post("/tese/checar-texto", json={"texto": " "}, headers={"Origin": origem})
            self.assertEqual(r.status_code, 403, origem)

    def test_site_o_proprio_painel_e_scripts_passam(self):
        for h in (SITE, {"Origin": "http://127.0.0.1:8765"}, {"Origin": "http://127.0.0.1:8000"}, {}):
            r = self.c.post("/tese/checar-texto", json={"texto": " "}, headers=h)
            self.assertEqual(r.status_code, 400, h)                                # chegou à rota: texto vazio

    def test_so_origem_conhecida_le_a_resposta(self):
        self.assertNotIn("access-control-allow-origin", self.c.get("/tese/regras", headers=ESTRANHO).headers)
        r = self.c.get("/tese/regras", headers=SITE)
        self.assertEqual(r.headers["access-control-allow-origin"], SITE["Origin"])

    def test_consulta_previa_do_navegador(self):
        pedido = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
        self.assertEqual(self.c.options("/estudo/ajudante", headers={**SITE, **pedido}).status_code, 200)
        self.assertEqual(self.c.options("/estudo/ajudante", headers={**ESTRANHO, **pedido}).status_code, 400)

    def test_dominio_alheio_apontado_para_o_pc_nao_le(self):
        self.assertEqual(self.c.get("/tese/regras", headers={"Host": "site-qualquer.example"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
