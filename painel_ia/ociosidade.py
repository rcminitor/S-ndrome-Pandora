"""Só trabalha na GPU quando o Romulo está longe do computador (teclado e mouse parados)."""
import ctypes
import time


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def minutos_sem_entrada() -> float:
    """Minutos desde o último teclado/mouse da sessão atual (Windows). Sem sessão, devolve 0."""
    if not hasattr(ctypes, "windll"):
        return 0.0
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    ms = (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return ms / 60000


def esperar(minimo: float, passou, ao_esperar=lambda: None, ocioso=minutos_sem_entrada,
            dormir=time.sleep, passo: float = 30) -> bool:
    """Espera até haver `minimo` min sem entrada. False se `passou()` (fim da janela) vier antes.
    `ao_esperar` roda uma vez quando ele está no computador (descarregar o modelo da placa)."""
    if minimo <= 0:
        return True
    avisou = False
    while True:
        if passou():
            return False
        if ocioso() >= minimo:
            return True
        if not avisou:
            ao_esperar()
            print(f"    Romulo no computador; espero {minimo:g} min sem uso para continuar...", flush=True)
            avisou = True
        dormir(passo)
