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


# ----------------------------------------------------------- janelas (F9)

SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_RESTORE = 9
_WM_CLOSE = 0x0010
_GW_OWNER = 4
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _titulo(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    tamanho = user32.GetWindowTextLengthW(hwnd)
    if not tamanho:
        return ""
    buffer = ctypes.create_unicode_buffer(tamanho + 1)
    user32.GetWindowTextW(hwnd, buffer, tamanho + 1)
    return buffer.value


def _escondida_pelo_dwm(hwnd: int) -> bool:
    """Apps da Store "suspensos" ficam visíveis para a API, mas escondidos (cloaked)."""
    valor = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd), _DWMWA_CLOAKED, ctypes.byref(valor), ctypes.sizeof(valor)
    )
    return bool(valor.value)


def listar_janelas() -> list[tuple[int, str, int]]:
    """(hwnd, título, pid) das janelas de programas que aparecem na barra de tarefas."""
    user32 = ctypes.windll.user32
    user32.GetWindowLongW.restype = ctypes.c_long
    janelas: list[tuple[int, str, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def ao_enumerar(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, _GW_OWNER):
            return True
        if user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW:
            return True
        titulo = _titulo(hwnd)
        if not titulo or titulo in ("Program Manager", "Windows Input Experience"):
            return True
        if _escondida_pelo_dwm(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        janelas.append((int(hwnd), titulo, int(pid.value)))
        return True

    user32.EnumWindows(ao_enumerar, 0)
    return janelas


def janela_em_foco() -> int:
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def focar_hwnd(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    if user32.GetForegroundWindow() == hwnd:
        return True
    # Mesmo truque do focar_janela: um Alt solto libera a troca de foco.
    _enviar([_tecla(0x12), _tecla(0x12, flags=KEYEVENTF_KEYUP)])
    ok = bool(user32.SetForegroundWindow(hwnd))
    _enviar([_tecla(0x1B), _tecla(0x1B, flags=KEYEVENTF_KEYUP)])
    return ok


def mostrar_janela(hwnd: int, modo: int) -> None:
    ctypes.windll.user32.ShowWindow(hwnd, modo)


def fechar_hwnd(hwnd: int) -> None:
    """Pede para a janela fechar (como clicar no X): o programa ainda pode perguntar."""
    ctypes.windll.user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)


def encaixar_hwnd(hwnd: int, lado: str) -> None:
    """Ocupa a metade esquerda/direita (ou superior/inferior) da área útil do monitor."""
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, SW_RESTORE)
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    area = info.rcWork
    largura, altura = area.right - area.left, area.bottom - area.top
    x, y, w, h = {
        "esquerda": (area.left, area.top, largura // 2, altura),
        "direita": (area.left + largura // 2, area.top, largura - largura // 2, altura),
        "cima": (area.left, area.top, largura, altura // 2),
        "baixo": (area.left, area.top + altura // 2, largura, altura - altura // 2),
    }[lado]
    # O Windows 10/11 tem bordas invisíveis de ~7 px; compensa para não sobrar fresta.
    externo, visivel = wintypes.RECT(), wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(externo))
    ctypes.windll.dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd),
        _DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(visivel),
        ctypes.sizeof(visivel),
    )
    esq = visivel.left - externo.left
    dir_ = externo.right - visivel.right
    base = externo.bottom - visivel.bottom
    user32.SetWindowPos(hwnd, 0, x - esq, y, w + esq + dir_, h + base, 0x0004 | 0x0040)


def combinacao_de_teclas(*vks: int) -> None:
    """Aperta as teclas em ordem e solta ao contrário (ex.: Win+D, Ctrl+V)."""
    _enviar(
        [_tecla(vk) for vk in vks] + [_tecla(vk, flags=KEYEVENTF_KEYUP) for vk in reversed(vks)]
    )


VK_LWIN = 0x5B
VK_CONTROL = 0x11


def mostrar_area_de_trabalho() -> None:
    combinacao_de_teclas(VK_LWIN, ord("D"))


def colar() -> None:
    combinacao_de_teclas(VK_CONTROL, ord("V"))


def escrever_area_transferencia(texto: str) -> None:
    import time

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    dados = ctypes.create_unicode_buffer(texto)
    tamanho = ctypes.sizeof(dados)
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("a área de transferência está ocupada")
    try:
        user32.EmptyClipboard()
        memoria = kernel32.GlobalAlloc(0x0002, tamanho)  # GMEM_MOVEABLE
        ponteiro = kernel32.GlobalLock(memoria)
        ctypes.memmove(ponteiro, dados, tamanho)
        kernel32.GlobalUnlock(memoria)
        if not user32.SetClipboardData(_CF_UNICODETEXT, memoria):
            raise OSError("SetClipboardData falhou")
    finally:
        user32.CloseClipboard()


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def mandar_para_lixeira(caminho: str) -> None:
    """Move para a Lixeira (dá para restaurar). Nunca apaga de vez."""
    operacao = _SHFILEOPSTRUCTW()
    operacao.wFunc = 3  # FO_DELETE
    operacao.pFrom = caminho + "\0"  # a API exige lista terminada em dois \0
    # FOF_ALLOWUNDO (Lixeira) | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    operacao.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400
    resultado = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operacao))
    if resultado != 0 or operacao.fAnyOperationsAborted:
        raise OSError(f"não consegui mandar para a Lixeira (código {resultado})")


def abrir_uri(uri: str) -> None:
    """Abre um endereço do próprio Windows (ex.: ms-settings:bluetooth)."""
    import os

    os.startfile(uri)  # type: ignore[attr-defined]
