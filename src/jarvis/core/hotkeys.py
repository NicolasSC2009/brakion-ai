"""Atalhos globais de teclado via API nativa do Windows (`RegisterHotKey`).

Por que não a biblioteca `keyboard`: ela instala um hook global e mantém o
próprio registro de quais teclas estão apertadas; nos testes da F3 esse
registro às vezes ficava com uma tecla "presa" e o atalho seguinte se perdia.
Com `RegisterHotKey`, quem reconhece a combinação é o próprio Windows: não há
estado nosso para dessincronizar, e antivírus implicam bem menos do que com
hooks de teclado.

Funcionamento: uma thread dedicada registra os atalhos e fica num loop de
mensagens (`GetMessageW`); cada WM_HOTKEY vira uma chamada no loop asyncio
via `call_soon_threadsafe`.

Limitações do Windows: um atalho já registrado por outro programa não pode
ser registrado de novo (avisamos no log), e janelas rodando como
administrador não repassam teclas para processos comuns.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import sys
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # segurar a tecla não dispara repetidamente
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_MODIFICADORES = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}
_TECLAS_ESPECIAIS = {
    "space": 0x20,
    "espaco": 0x20,
    "enter": 0x0D,
    "esc": 0x1B,
    "pause": 0x13,
    "home": 0x24,
    "end": 0x23,
    "insert": 0x2D,
    "delete": 0x2E,
}


class AtalhoInvalido(ValueError):
    pass


def interpretar_atalho(texto: str) -> tuple[int, int]:
    """'ctrl+alt+j' → (modificadores, código virtual da tecla)."""
    partes = [p.strip().lower() for p in texto.split("+") if p.strip()]
    if not partes:
        raise AtalhoInvalido("Atalho vazio.")
    modificadores = MOD_NOREPEAT
    tecla: int | None = None
    for parte in partes:
        if parte in _MODIFICADORES:
            modificadores |= _MODIFICADORES[parte]
        elif tecla is not None:
            raise AtalhoInvalido(f"'{texto}' tem mais de uma tecla principal.")
        else:
            tecla = _codigo_tecla(parte, texto)
    if tecla is None:
        raise AtalhoInvalido(f"'{texto}' não tem tecla principal, só modificadores.")
    return modificadores, tecla


def _codigo_tecla(parte: str, texto: str) -> int:
    if len(parte) == 1 and (parte.isalpha() or parte.isdigit()):
        return ord(parte.upper())
    if parte.startswith("f") and parte[1:].isdigit() and 1 <= int(parte[1:]) <= 24:
        return 0x70 + int(parte[1:]) - 1
    if parte in _TECLAS_ESPECIAIS:
        return _TECLAS_ESPECIAIS[parte]
    raise AtalhoInvalido(f"Tecla desconhecida '{parte}' em '{texto}'.")


class Atalhos:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._pedidos: list[tuple[int, int, str, Callable[[], None]]] = []
        self._acoes: dict[int, Callable[[], None]] = {}
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._pronto = threading.Event()

    def registrar(self, combinacao: str, acao: Callable[[], None]) -> None:
        """Agenda o registro; os atalhos passam a valer em `iniciar()`."""
        modificadores, tecla = interpretar_atalho(combinacao)
        self._pedidos.append((modificadores, tecla, combinacao, acao))
        if self._thread is not None:
            raise RuntimeError("Registre todos os atalhos antes de iniciar().")

    def iniciar(self) -> None:
        if sys.platform != "win32":
            log.warning("Atalhos globais só estão implementados para Windows")
            return
        self._thread = threading.Thread(target=self._rodar, name="atalhos", daemon=True)
        self._thread.start()
        self._pronto.wait(timeout=5)

    def remover_todos(self) -> None:
        if self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._thread = None
        self._thread_id = None

    def _rodar(self) -> None:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        # RegisterHotKey precisa ser chamado na MESMA thread que lê as mensagens.
        for indice, (modificadores, tecla, nome, acao) in enumerate(self._pedidos, start=1):
            if user32.RegisterHotKey(None, indice, modificadores, tecla):
                self._acoes[indice] = acao
                log.info("Atalho registrado: %s", nome)
            else:
                log.error("Não consegui registrar %s (outro programa já usa?)", nome)
        self._pronto.set()

        mensagem = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(mensagem), None, 0, 0) > 0:
                if mensagem.message == WM_HOTKEY:
                    acao = self._acoes.get(mensagem.wParam)
                    if acao is not None:
                        self._loop.call_soon_threadsafe(acao)
        finally:
            for indice in self._acoes:
                user32.UnregisterHotKey(None, indice)
            self._acoes.clear()
