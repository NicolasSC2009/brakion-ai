"""Chamadas diretas à API do Windows (teclado, mídia, tela, energia, notificações).

Tudo o que mexe no sistema de verdade fica isolado aqui. As skills chamam
estas funções e os testes as substituem por versões falsas, então rodar
`pytest` nunca bloqueia a tela, digita nada ou desliga o PC.
"""

from __future__ import annotations

import ctypes
import logging
import subprocess
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_RETURN = 0x0D
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3

# Sem janela de console piscando ao chamar `shutdown`, `taskkill` etc.
_SEM_JANELA = 0x08000000 if sys.platform == "win32" else 0


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _UNIAO(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _UNIAO)]


def _tecla(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    entrada = _INPUT(type=INPUT_KEYBOARD)
    entrada.u.ki = _KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=None)
    return entrada


def _enviar(entradas: list[_INPUT]) -> None:
    if not entradas:
        return
    vetor = (_INPUT * len(entradas))(*entradas)
    enviados = ctypes.windll.user32.SendInput(len(entradas), vetor, ctypes.sizeof(_INPUT))
    if enviados != len(entradas):
        raise OSError("O Windows recusou parte das teclas (janela de administrador em foco?)")


def eventos_de_texto(texto: str) -> list[tuple[int, int, int]]:
    """Converte texto em eventos (vk, scan, flags). Separado para ser testável.

    Usa KEYEVENTF_UNICODE: cada caractere vai como código UTF-16, então
    acentos e "ç" funcionam em qualquer layout de teclado. Quebra de linha
    vira um Enter de verdade.
    """
    eventos: list[tuple[int, int, int]] = []
    for caractere in texto.replace("\r\n", "\n"):
        if caractere == "\n":
            eventos += [(VK_RETURN, 0, 0), (VK_RETURN, 0, KEYEVENTF_KEYUP)]
            continue
        unidades = caractere.encode("utf-16-le")
        for i in range(0, len(unidades), 2):
            codigo = int.from_bytes(unidades[i : i + 2], "little")
            eventos += [
                (0, codigo, KEYEVENTF_UNICODE),
                (0, codigo, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP),
            ]
    return eventos


def digitar(texto: str) -> None:
    """Digita o texto na janela em foco."""
    _enviar([_tecla(vk, scan, flags) for vk, scan, flags in eventos_de_texto(texto)])


def tecla_de_midia(vk: int) -> None:
    _enviar([_tecla(vk), _tecla(vk, flags=KEYEVENTF_KEYUP)])


def bloquear_tela() -> None:
    if not ctypes.windll.user32.LockWorkStation():
        raise OSError("LockWorkStation falhou")


def suspender() -> None:
    # bHibernate=False → suspensão (não hibernação); bForce=True; bWakeupEventsDisabled=False
    if not ctypes.windll.powrprof.SetSuspendState(False, True, False):
        raise OSError("SetSuspendState falhou")


def executar(comando: list[str]) -> subprocess.CompletedProcess[str]:
    """Roda um programa do sistema SEM shell (os argumentos nunca são interpretados)."""
    log.info("Executando: %s", comando)
    return subprocess.run(
        comando,
        capture_output=True,
        text=True,
        # Sem isso o Python lê como cp1252 e quebra com a saída UTF-8 do PowerShell.
        encoding="utf-8",
        errors="replace",
        timeout=15,
        creationflags=_SEM_JANELA,
    )


def notificar(titulo: str, mensagem: str) -> None:
    """Notificação do Windows (canto da tela / central de notificações)."""
    try:
        from winotify import Notification

        Notification(app_id="Jarvis", title=titulo, msg=mensagem, duration="long").show()
    except Exception as erro:
        log.warning("Não consegui mostrar a notificação: %s", erro)
