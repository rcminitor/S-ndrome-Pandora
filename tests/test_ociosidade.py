"""Trava de ociosidade da tradução na GPU: sem rodar GPU nem Ollama."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel_ia"))
import ociosidade  # noqa: E402


class OciosidadeTeste(unittest.TestCase):
    def test_desligada_nao_espera(self):
        self.assertTrue(ociosidade.esperar(0, lambda: False, ocioso=lambda: 0, dormir=lambda s: self.fail()))

    def test_espera_ate_ficar_ocioso_e_descarrega_uma_vez(self):
        leituras, chamadas = iter([0, 2, 16]), []
        ok = ociosidade.esperar(15, lambda: False, lambda: chamadas.append(1),
                                ocioso=lambda: next(leituras), dormir=lambda s: None)
        self.assertTrue(ok)
        self.assertEqual(chamadas, [1])

    def test_desiste_quando_acaba_a_janela(self):
        fim = iter([False, False, True])
        ok = ociosidade.esperar(15, lambda: next(fim), ocioso=lambda: 0, dormir=lambda s: None)
        self.assertFalse(ok)

    def test_leitura_real_do_windows(self):
        self.assertGreaterEqual(ociosidade.minutos_sem_entrada(), 0)


if __name__ == "__main__":
    unittest.main()
