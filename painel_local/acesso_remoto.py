"""Endereço do computador na rede particular do Tailscale, para abrir os painéis no celular.

Os painéis continuam escutando só em 127.0.0.1; quem atende o celular é o "tailscale serve", por HTTPS:
porta 443 -> Painel de Estudo (8765) e porta 8443 -> Painel IA (8000).
O endereço fica em _local/endereco_remoto.txt (fora do Git). Sem o arquivo, nada é liberado."""
import re
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parents[1] / "_local" / "endereco_remoto.txt"
PORTA_IA = 8443
_VALIDO = re.compile(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net")


def endereco_remoto(arquivo: Path = ARQUIVO) -> str:
    """'meu-pc.minha-rede.ts.net' ou ''. Só vale nome completo do Tailscale, sem curinga nem outro domínio."""
    try:
        nome = arquivo.read_text(encoding="utf-8-sig").strip().lower()
    except (OSError, UnicodeDecodeError):
        return ""
    return nome if _VALIDO.fullmatch(nome) else ""


def origens_remotas(nome: str) -> list[str]:
    return [f"https://{nome}", f"https://{nome}:{PORTA_IA}"] if nome else []
