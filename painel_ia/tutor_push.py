# -*- coding: utf-8 -*-
"""Avisos do Tutor que tocam com a página fechada, no computador, no notebook e no iPhone (Web Push).

Quem entrega é o serviço do próprio navegador (Apple, Google, Mozilla ou Microsoft). O texto vai cifrado de ponta a
ponta (RFC 8291): só o aparelho dele lê. Nada sai daqui antes de ele ligar os avisos em um aparelho.
A chave e os aparelhos ficam no banco local do Tutor, fora do Git.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from tutor_rotina import banco

# Endereço de entrega só destes serviços: um endereço qualquer faria este computador chamar outro site.
SERVICOS = ("push.apple.com", "googleapis.com", "google.com", "push.services.mozilla.com", "notify.windows.com")
CONTATO = "mailto:tutor@example.com"      # o protocolo pede um contato; genérico de propósito, sem dado dele
VALIDADE = 3600                           # segundos: aviso de bloco velho não interessa

ESQUEMA = """
CREATE TABLE IF NOT EXISTS aviso_chave (id INTEGER PRIMARY KEY CHECK (id = 1), privada TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS aviso_aparelho (endpoint TEXT PRIMARY KEY, p256dh TEXT NOT NULL, auth TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS aviso_enviado (chave TEXT PRIMARY KEY, em TEXT NOT NULL);
"""


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _ponto(publica: ec.EllipticCurvePublicKey) -> bytes:
    return publica.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _derivar(sal: bytes, segredo: bytes, info: bytes, tamanho: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=tamanho, salt=sal, info=info).derive(segredo)


def cifrar(texto: bytes, p256dh: str, auth: str, efemera: ec.EllipticCurvePrivateKey | None = None,
           sal: bytes | None = None) -> bytes:
    """Corpo aes128gcm (RFC 8188 e 8291). `efemera` e `sal` só são passados no teste com o exemplo da norma."""
    efemera, sal = efemera or ec.generate_private_key(ec.SECP256R1()), sal or os.urandom(16)
    do_aparelho = _de_b64(p256dh)
    minha = _ponto(efemera.public_key())
    comum = efemera.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), do_aparelho))
    base = _derivar(_de_b64(auth), comum, b"WebPush: info\0" + do_aparelho + minha, 32)
    chave = _derivar(sal, base, b"Content-Encoding: aes128gcm\0", 16)
    unico = _derivar(sal, base, b"Content-Encoding: nonce\0", 12)
    return sal + (4096).to_bytes(4, "big") + bytes([len(minha)]) + minha + AESGCM(chave).encrypt(unico, texto + b"\x02", None)


def _chave(con) -> ec.EllipticCurvePrivateKey:
    """Chave deste Tutor (VAPID), criada na primeira vez que ele liga os avisos."""
    r = con.execute("SELECT privada FROM aviso_chave").fetchone()
    if r:
        return ec.derive_private_key(int(r["privada"], 16), ec.SECP256R1())
    nova = ec.generate_private_key(ec.SECP256R1())
    con.execute("INSERT INTO aviso_chave (id, privada) VALUES (1, ?)", (f"{nova.private_numbers().private_value:064x}",))
    return nova


def autorizacao(endpoint: str, privada: ec.EllipticCurvePrivateKey, agora: float | None = None) -> str:
    """Assinatura VAPID (RFC 8292), que prova ao serviço de entrega que o aviso veio deste Tutor."""
    partes = urlsplit(endpoint)
    conteudo = {"aud": f"{partes.scheme}://{partes.netloc}", "exp": int(agora or time.time()) + 12 * 3600, "sub": CONTATO}
    corpo = ".".join(_b64(json.dumps(x, separators=(",", ":")).encode()) for x in ({"typ": "JWT", "alg": "ES256"}, conteudo))
    r, s = decode_dss_signature(privada.sign(corpo.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={corpo}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={_b64(_ponto(privada.public_key()))}"


# ---------------------------------------------------------------- aparelhos

def situacao(db: Path) -> dict:
    with banco(db, ESQUEMA) as con:
        return {"chave": _b64(_ponto(_chave(con).public_key())),
                "aparelhos": con.execute("SELECT COUNT(*) FROM aviso_aparelho").fetchone()[0]}


def ligar(db: Path, assinatura: dict) -> str:
    endpoint, chaves = str(assinatura.get("endpoint") or ""), assinatura.get("keys") or {}
    partes = urlsplit(endpoint)
    servidor = partes.hostname or ""
    if partes.scheme != "https" or not any(servidor == s or servidor.endswith("." + s) for s in SERVICOS):
        raise ValueError("Este navegador usa um serviço de avisos que o Tutor não conhece.")
    try:
        cifrar(b"", chaves["p256dh"], chaves["auth"])
    except Exception as exc:
        raise ValueError("O navegador mandou uma chave de aviso inválida. Desligue e ligue de novo.") from exc
    with banco(db, ESQUEMA) as con:
        con.execute("INSERT OR REPLACE INTO aviso_aparelho (endpoint, p256dh, auth) VALUES (?, ?, ?)",
                    (endpoint, chaves["p256dh"], chaves["auth"]))
    return "Avisos ligados neste aparelho."


def desligar(db: Path, endpoint: str) -> str:
    with banco(db, ESQUEMA) as con:
        con.execute("DELETE FROM aviso_aparelho WHERE endpoint = ?", (endpoint,))
    return "Avisos desligados neste aparelho."


# ---------------------------------------------------------------- envio

def entregar(db: Path, aviso: dict, endpoint: str = "") -> int:
    """Manda o aviso a todos os aparelhos (ou a um só) e devolve quantos serviços aceitaram."""
    with banco(db, ESQUEMA) as con:
        privada = _chave(con)
        aparelhos = [dict(r) for r in con.execute("SELECT * FROM aviso_aparelho WHERE ? IN ('', endpoint)", (endpoint,))]
    texto = json.dumps({"titulo": aviso["titulo"][:80], "texto": aviso["texto"][:300], "chave": aviso["chave"][:80]},
                       ensure_ascii=False).encode()
    aceitos = 0
    for a in aparelhos:                       # fora da transação: a rede pode demorar
        try:
            r = requests.post(a["endpoint"], data=cifrar(texto, a["p256dh"], a["auth"]), timeout=10, allow_redirects=False,
                              headers={"Authorization": autorizacao(a["endpoint"], privada), "Content-Encoding": "aes128gcm",
                                       "Content-Type": "application/octet-stream", "TTL": str(VALIDADE), "Urgency": "high"})
        except requests.RequestException as exc:
            print(f"AVISO: não consegui entregar o aviso do Tutor: {type(exc).__name__}", file=sys.stderr, flush=True)
            continue
        if r.status_code in (404, 410):       # ele desligou os avisos no navegador ou apagou o app
            desligar(db, a["endpoint"])
        elif r.ok:
            aceitos += 1
        else:
            print(f"AVISO: o serviço de avisos respondeu {r.status_code}: {r.text[:200]}", file=sys.stderr, flush=True)
    return aceitos


def avisar(db: Path, ler_dia: Callable[[], dict]) -> int:
    """Envia o que há de novo, uma vez por assunto. Sem entrega aceita, tenta de novo no minuto seguinte."""
    with banco(db, ESQUEMA) as con:
        if not con.execute("SELECT 1 FROM aviso_aparelho LIMIT 1").fetchone():
            return 0
        enviados = {r["chave"] for r in con.execute("SELECT chave FROM aviso_enviado")}
    dia = ler_dia()
    novos = [a for a in dia["terminados"] + [{"chave": c["chave"], "titulo": c["empurrar"], "texto": c["texto"]}
                                             for c in dia["cobrancas"] if c["empurrar"]] if a["chave"] not in enviados]
    total = 0
    for aviso in novos:
        if entregar(db, aviso):
            total += 1
            with banco(db, ESQUEMA) as con:
                con.execute("INSERT OR IGNORE INTO aviso_enviado (chave, em) VALUES (?, ?)",
                            (aviso["chave"], datetime.now().isoformat(timespec="seconds")))
                con.execute("DELETE FROM aviso_enviado WHERE em < date('now', '-60 days')")
    return total


def vigiar(db: Path, ler_dia: Callable[[], dict], parar: threading.Event, intervalo: float = 60) -> None:
    """Olha o dia a cada minuto enquanto o Painel IA estiver ligado."""
    while not parar.wait(intervalo):
        try:
            avisar(db, ler_dia)
        except Exception as exc:              # uma falha não pode calar os avisos seguintes
            print(f"AVISO: a ronda de avisos do Tutor falhou: {exc}", file=sys.stderr, flush=True)
