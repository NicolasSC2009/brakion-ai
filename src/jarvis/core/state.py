"""Estados do assistente.

Na F1 só OCIOSO e PENSANDO são usados (modo texto). OUVINDO e FALANDO
entram com a voz na F2/F3, junto com as transições e o barge-in.
"""

from __future__ import annotations

from enum import StrEnum


class Estado(StrEnum):
    OCIOSO = "ocioso"
    OUVINDO = "ouvindo"
    PENSANDO = "pensando"
    FALANDO = "falando"
