"""Avisos com a página fechada: cifra igual à da norma, só serviços conhecidos, cada assunto uma vez.
Nada sai para a internet: a entrega é trocada por uma de mentira."""
import base64
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel_ia"))
import tutor_push as push  # noqa: E402

ENDPOINT = "https://web.push.apple.com/Qx-de-mentira"


def b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def ponto(publica) -> bytes:
    return publica.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


class Aparelho:
    """O outro lado: tem a chave privada e abre o que o Tutor mandou."""

    def __init__(self):
        self.privada = ec.generate_private_key(ec.SECP256R1())
        self.auth = bytes(range(16))
        self.assinatura = {"endpoint": ENDPOINT, "keys": {"p256dh": b64(ponto(self.privada.public_key())), "auth": b64(self.auth)}}

    def abrir(self, corpo: bytes) -> dict:
        sal, tamanho = corpo[:16], corpo[20]
        do_tutor = corpo[21:21 + tamanho]
        comum = self.privada.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), do_tutor))

        def derivar(sal_, segredo, info, n):
            return HKDF(algorithm=hashes.SHA256(), length=n, salt=sal_, info=info).derive(segredo)

        base = derivar(self.auth, comum, b"WebPush: info\0" + ponto(self.privada.public_key()) + do_tutor, 32)
        chave = derivar(sal, base, b"Content-Encoding: aes128gcm\0", 16)
        unico = derivar(sal, base, b"Content-Encoding: nonce\0", 12)
        return json.loads(AESGCM(chave).decrypt(unico, corpo[21 + tamanho:], None).rstrip(b"\x02"))


@pytest.fixture
def entregas(monkeypatch):
    feitas, resposta = [], SimpleNamespace(status_code=201, ok=True, text="")

    def postar(url, data=None, headers=None, **mais):
        feitas.append(SimpleNamespace(url=url, corpo=data, cabecalhos=headers))
        return resposta

    monkeypatch.setattr(push.requests, "post", postar)
    return SimpleNamespace(feitas=feitas, resposta=resposta)


def test_cifra_igual_ao_exemplo_da_norma():
    """RFC 8291, apêndice A."""
    efemera = ec.derive_private_key(
        int.from_bytes(de_b64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    saida = push.cifrar(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg", efemera, de_b64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert b64(saida) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
        "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_assinatura_confere_com_a_chave_publica():
    privada = ec.generate_private_key(ec.SECP256R1())
    cabecalho = push.autorizacao(ENDPOINT, privada, agora=1_000_000)
    token, chave = cabecalho.removeprefix("vapid t=").split(", k=")
    assert de_b64(chave) == ponto(privada.public_key())
    corpo, assinatura = token.rsplit(".", 1)
    bruta = de_b64(assinatura)
    privada.public_key().verify(encode_dss_signature(int.from_bytes(bruta[:32], "big"), int.from_bytes(bruta[32:], "big")),
                                corpo.encode(), ec.ECDSA(hashes.SHA256()))
    conteudo = json.loads(de_b64(corpo.split(".")[1]))
    assert conteudo["aud"] == "https://web.push.apple.com" and conteudo["exp"] == 1_000_000 + 12 * 3600
    assert "rcminitor" not in conteudo["sub"] and "romulo" not in conteudo["sub"].lower()   # sem dado pessoal


def test_so_servicos_de_aviso_conhecidos(tmp_path):
    db, chaves = tmp_path / "a.db", Aparelho().assinatura["keys"]
    for endpoint in ("https://exemplo.com/x", "http://fcm.googleapis.com/x", "https://googleapis.com.exemplo.net/x", ""):
        with pytest.raises(ValueError):
            push.ligar(db, {"endpoint": endpoint, "keys": chaves})
    with pytest.raises(ValueError):
        push.ligar(db, {"endpoint": ENDPOINT, "keys": {"p256dh": "lixo", "auth": "x"}})
    assert push.situacao(db)["aparelhos"] == 0


def test_aviso_chega_cifrado_e_aparelho_que_sumiu_e_esquecido(tmp_path, entregas):
    db, aparelho = tmp_path / "a.db", Aparelho()
    push.ligar(db, aparelho.assinatura)
    aviso = {"titulo": "Hora de começar", "texto": "Escrita 1 começou às 08:00.", "chave": "comecar:x"}
    assert push.entregar(db, aviso) == 1
    enviado = entregas.feitas[0]
    assert enviado.url == ENDPOINT and enviado.cabecalhos["Content-Encoding"] == "aes128gcm"
    assert aparelho.abrir(enviado.corpo) == aviso and b"Escrita" not in enviado.corpo
    entregas.resposta.status_code, entregas.resposta.ok = 410, False
    assert push.entregar(db, aviso) == 0 and push.situacao(db)["aparelhos"] == 0


def test_cada_assunto_toca_uma_vez(tmp_path, entregas):
    db, lidos = tmp_path / "a.db", []
    dia = {"terminados": [{"chave": "fim:1", "titulo": "Escrita concluída", "texto": "Pausa."}],
           "cobrancas": [{"chave": "comecar:y", "empurrar": "Hora de começar", "texto": "t"},
                         {"chave": "quieta", "empurrar": "", "texto": "t"}]}

    def ler():
        lidos.append(1)
        return dia

    assert push.avisar(db, ler) == 0 and not lidos          # sem aparelho ligado, nem olha o dia
    push.ligar(db, Aparelho().assinatura)
    assert push.avisar(db, ler) == 2 and push.avisar(db, ler) == 0
    assert len(entregas.feitas) == 2


def test_a_ronda_para_quando_o_painel_desliga(tmp_path):
    parar = threading.Event()
    parar.set()
    push.vigiar(tmp_path / "a.db", lambda: {}, parar, intervalo=0.01)
