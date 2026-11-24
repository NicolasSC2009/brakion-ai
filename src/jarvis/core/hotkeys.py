"""Atalhos globais de teclado (funcionam com qualquer janela em foco).

A biblioteca `keyboard` chama o callback na thread dela; aqui fazemos a
ponte para o loop asyncio com `call_soon_threadsafe`, que é a única forma
segura de mexer em objetos do asyncio a partir de outra thread.

Limitação do Windows: se a janela em foco estiver rodando como
administrador, um processo comum não recebe as teclas dela.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable

log = logging.getLogger(__name__)


class Atalhos:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._registrados: list[object] = []

    def registrar(self, combinacao: str, acao: Callable[[], None]) -> None:
        import keyboard

        def ponte() -> None:
            self._loop.call_soon_threadsafe(acao)

        # suppress=False: a tecla continua chegando ao programa em foco.
        self._registrados.append(keyboard.add_hotkey(combinacao, ponte, suppress=False))
        log.info("Atalho registrado: %s", combinacao)

    def remover_todos(self) -> None:
        import keyboard

        for registro in self._registrados:
            with contextlib.suppress(KeyError, ValueError):
                keyboard.remove_hotkey(registro)
        self._registrados.clear()
