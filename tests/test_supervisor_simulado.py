import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest


spec = importlib.util.spec_from_file_location(
    "supervisor_simulado", Path(__file__).resolve().parents[1] / "scripts/supervisor_simulado.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class SupervisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.s = m.Supervisor(self.root / "run", self.root / "controle")
        self.s.iniciar(3)

    def test_falha_retoma_primeiro_bloco_nao_confirmado(self):
        chamadas = []
        def executar(a, b, cancelado):
            chamadas.append((a, b))
            return "queda_simulada" if (a, b) == (m.AGENTES[0], 1) else "ok"
        estado = self.s.continuar(executar)
        self.assertEqual(chamadas, [(m.AGENTES[0], 0), (m.AGENTES[0], 1),
                                   (m.AGENTES[1], 1), (m.AGENTES[1], 2)])
        self.assertEqual(estado["status"], "concluido")

    def test_parada_durante_bloco_bloqueia_ambos_e_nova_instancia(self):
        iniciou, liberar = threading.Event(), threading.Event()
        resultado, chamadas = [], []
        def executar(a, b, cancelado):
            chamadas.append((a, b))
            iniciou.set()
            self.assertTrue(liberar.wait(3))
            self.assertTrue(cancelado())
            return "ok"  # Mesmo um retorno tardio não confirma o bloco.
        t = threading.Thread(target=lambda: resultado.append(self.s.continuar(executar)))
        t.start()
        try:
            self.assertTrue(iniciou.wait(3))
            m.pedir_parada(self.s.controle)
        finally:
            liberar.set()
            t.join(4)
        self.assertFalse(t.is_alive())
        self.assertEqual(resultado[0]["status"], "parado_usuario")
        self.assertEqual(resultado[0]["confirmados"], [])
        self.assertEqual(resultado[0]["agentes_bloqueados"], list(m.AGENTES))
        outra = m.Supervisor(self.s.pasta, self.s.controle)
        outra.continuar(lambda *args: self.fail("Não pode reiniciar"))
        self.assertEqual(len(chamadas), 1)
        with self.assertRaises(RuntimeError):
            m.Supervisor(self.root / "outra", self.s.controle).iniciar()

    def test_parada_tem_prioridade_sobre_falha(self):
        def executar(*args):
            m.pedir_parada(self.s.controle)
            return "falha_transitoria"
        s = self.s.continuar(executar)
        self.assertEqual(s["trocas"], 0)
        self.assertEqual(s["status"], "parado_usuario")

    def test_fim_turno_nao_dispara_troca(self):
        s = self.s.continuar(lambda *args: "fim_turno")
        self.assertEqual(s["status"], "aguardando")
        self.assertEqual(s["trocas"], 0)
        outra = m.Supervisor(self.s.pasta, self.s.controle)
        self.assertEqual(outra.continuar()["status"], "concluido")

    def test_interrupcao_usuario_persiste_parada(self):
        def executar(*args):
            raise KeyboardInterrupt()
        self.assertEqual(self.s.continuar(executar)["status"], "parado_usuario")
        self.assertTrue(self.s.parado())

    def test_erro_desconhecido_bloqueia(self):
        def executar(*args):
            raise OSError("erro não classificado")
        self.assertEqual(self.s.continuar(executar)["status"], "erro_bloqueante")

    def test_falhas_repetidas_tem_limite(self):
        s = self.s.continuar(lambda *args: "limite_contexto")
        self.assertEqual(s["status"], "limite_trocas")
        self.assertEqual(s["confirmados"], [])

    def test_lock_impede_segundo_supervisor(self):
        with m.exclusividade(self.s.controle):
            with self.assertRaises(FileExistsError):
                self.s.continuar()
            m.pedir_parada(self.s.controle)  # Parar funciona mesmo com lock ocupado.
        self.assertTrue(self.s.parado())

    def test_evidencia_alterada_bloqueia_retomada(self):
        self.s.continuar(lambda a,b,c: "ok" if b == 0 else "fim_turno")
        (self.s.pasta / "bloco-0.json").write_text("alterado", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.s.continuar()

    def test_checkpoint_invalido_bloqueia(self):
        s = m.ler(self.s.arquivo)
        s["proximo"] = 1
        m.salvar(self.s.arquivo, s)
        with self.assertRaises(ValueError):
            self.s.continuar()

    def test_queda_sem_checkpoint_repete_apenas_bloco_pendente(self):
        self.s.continuar(lambda a,b,c: "ok" if b == 0 else "fim_turno")
        s = m.ler(self.s.arquivo)
        s.update(ativo=m.AGENTES[0], status="executando")
        m.salvar(self.s.arquivo, s)
        vistos = []
        def executar(a,b,c):
            vistos.append(b)
            return "ok"
        self.s.continuar(executar)
        self.assertEqual(vistos, [1, 2])

    def test_conclusao_nao_inicia_outro_agente(self):
        self.s.continuar()
        s = self.s.continuar(lambda *args: self.fail("Já concluído"))
        self.assertEqual(s["trocas"], 0)


if __name__ == "__main__":
    unittest.main()
