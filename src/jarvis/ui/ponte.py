"""Ponte entre o barramento (qualquer thread) e a interface Qt (thread principal).

Widgets Qt só podem ser mexidos na thread da interface. O barramento chama
os assinantes na thread de quem publicou (a da voz), então aqui o evento
vira um sinal Qt: o Qt enfileira e entrega na thread certa sozinho.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Signal

from jarvis.core.events import Barramento


class Ponte(QObject):
    evento = Signal(str, object)

    def __init__(self, barramento: Barramento) -> None:
        super().__init__()
        self._barramento = barramento
        barramento.assinar(self._ao_publicar)

    def _ao_publicar(self, tipo: str, dados: Any) -> None:
        self.evento.emit(tipo, dados)

    def desligar(self) -> None:
        self._barramento.cancelar(self._ao_publicar)
