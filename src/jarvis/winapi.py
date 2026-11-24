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


# ---------- usados pelo agente de jogos (F6) ----------

VK_SPACE = 0x20
VK_UP = 0x26
VK_DOWN = 0x28
VK_F12 = 0x7B
KEYEVENTF_EXTENDEDKEY = 0x0001
_TECLAS_ESTENDIDAS = {VK_UP, VK_DOWN}


def tecla_baixo(vk: int) -> None:
    flags = KEYEVENTF_EXTENDEDKEY if vk in _TECLAS_ESTENDIDAS else 0
    _enviar([_tecla(vk, flags=flags)])


def tecla_cima(vk: int) -> None:
    flags = KEYEVENTF_EXTENDEDKEY if vk in _TECLAS_ESTENDIDAS else 0
    _enviar([_tecla(vk, flags=flags | KEYEVENTF_KEYUP)])


def tecla_esta_pressionada(vk: int) -> bool:
    """Estado físico da tecla agora (funciona com qualquer janela em foco, sem hook)."""
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def posicao_cursor() -> tuple[int, int]:
    ponto = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(ponto))
    return ponto.x, ponto.y


MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
INPUT_MOUSE = 0


def clicar(x: int, y: int) -> None:
    """Clique esquerdo na posição da tela; o cursor volta para onde estava."""
    user32 = ctypes.windll.user32
    antes = posicao_cursor()
    user32.SetCursorPos(x, y)
    eventos = []
    for flag in (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP):
        entrada = _INPUT(type=INPUT_MOUSE)
        entrada.u.mi = _MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flag, time=0, dwExtraInfo=None)
        eventos.append(entrada)
    _enviar(eventos)
    user32.SetCursorPos(*antes)


def titulos_de_janelas() -> list[str]:
    """Títulos das janelas visíveis (para depuração)."""
    user32 = ctypes.windll.user32
    titulos: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def ao_enumerar(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            tamanho = user32.GetWindowTextLengthW(hwnd)
            if tamanho:
                buffer = ctypes.create_unicode_buffer(tamanho + 1)
                user32.GetWindowTextW(hwnd, buffer, tamanho + 1)
                titulos.append(buffer.value)
        return True

    user32.EnumWindows(ao_enumerar, 0)
    return titulos


def retangulo_janela(trecho_titulo: str) -> tuple[int, int, int, int] | None:
    """(esquerda, topo, direita, base) da janela cujo título contém o trecho."""
    hwnd = _achar_janela(trecho_titulo)
    if hwnd is None:
        return None
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _achar_janela(trecho_titulo: str) -> int | None:
    user32 = ctypes.windll.user32
    encontrada: list[int] = []
    alvo = trecho_titulo.casefold()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def ao_enumerar(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        tamanho = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(tamanho + 1)
        user32.GetWindowTextW(hwnd, buffer, tamanho + 1)
        if alvo in buffer.value.casefold():
            encontrada.append(hwnd)
            return False
        return True

    user32.EnumWindows(ao_enumerar, 0)
    return encontrada[0] if encontrada else None


def focar_janela(trecho_titulo: str) -> bool:
    """Traz para a frente a primeira janela visível cujo título contém o trecho."""
    user32 = ctypes.windll.user32
    hwnd = _achar_janela(trecho_titulo)
    if hwnd is None:
        return False
    if user32.GetForegroundWindow() == hwnd:
        return True
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # O Windows só deixa trocar o foco se o processo "acabou de receber uma tecla";
    # um Alt solto destrava essa proteção contra roubo de foco. Só quando a janela
    # NÃO está na frente: com ela em foco, o Alt abriria o menu do Chrome.
    _enviar([_tecla(0x12), _tecla(0x12, flags=KEYEVENTF_KEYUP)])
    ok = bool(user32.SetForegroundWindow(hwnd))
    # O Alt pode ter ativado a barra de menu; um Esc desfaz sem efeito colateral.
    _enviar([_tecla(0x1B), _tecla(0x1B, flags=KEYEVENTF_KEYUP)])
    return ok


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

        Notification(app_id=titulo, title=titulo, msg=mensagem, duration="long").show()
    except Exception as erro:
        log.warning("Não consegui mostrar a notificação: %s", erro)


_CF_UNICODETEXT = 13


def ler_area_transferencia() -> str:
    """Texto copiado (Ctrl+C). Vazio se não houver texto."""
    import time

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    # Outro programa pode estar com a área de transferência aberta: tenta algumas vezes.
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("a área de transferência está ocupada")
    try:
        identificador = user32.GetClipboardData(_CF_UNICODETEXT)
        if not identificador:
            return ""
        ponteiro = kernel32.GlobalLock(identificador)
        if not ponteiro:
            return ""
        try:
            return ctypes.wstring_at(ponteiro)
        finally:
            kernel32.GlobalUnlock(identificador)
    finally:
        user32.CloseClipboard()
