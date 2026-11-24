"""Barramento de eventos entre o núcleo (voz, asyncio) e a interface (HUD, bandeja).

O núcleo publica o que acontece ("estado", "usuario", "resposta"...) sem
saber se existe interface; a interface assina e reage. Cada assinante é
chamado na thread de quem publicou, por isso a interface Qt repassa para a
thread dela com um sinal (ui/ponte.py), que é a forma segura de mexer em
widgets a partir de outra thread.

Tipos de evento publicados:
    estado            (estado: str, ativacao: str)
    usuario           texto que você disse
    resposta_inicio   —
    resposta_parcial  pedaço de texto da resposta
    resposta_fim      texto completo
    status            aviso curto ("Ouvindo...", "(não entendi)")
    nao_perturbe      bool
    jogo              desenho do tabuleiro (str) ou None
    hud_alternar      — (atalho de mostrar/esconder o HUD)
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

Assinante = Callable[[str, Any], None]


class Barramento:
    def __init__(self) -> None:
        self._assinantes: list[Assinante] = []
        self._trava = threading.Lock()

    def assinar(self, assinante: Assinante) -> None:
        with self._trava:
            self._assinantes.append(assinante)

    def cancelar(self, assinante: Assinante) -> None:
        with self._trava:
            if assinante in self._assinantes:
                self._assinantes.remove(assinante)

    def publicar(self, tipo: str, dados: Any = None) -> None:
        with self._trava:
            assinantes = list(self._assinantes)
        for assinante in assinantes:
            try:
                assinante(tipo, dados)
            except Exception:
                # Um assinante com defeito (ex.: a interface) nunca derruba a voz.
                log.exception("Assinante de eventos falhou (%s)", tipo)
