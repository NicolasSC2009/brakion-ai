"""Comandos de voz que mudam o modo de ativação.

São tratados antes do LLM, localmente, porque precisam funcionar mesmo com
o Jarvis "dormindo" (quando nada vai para a nuvem) e precisam ser
previsíveis: "pode descansar" nunca deve virar uma conversa.
"""

from __future__ import annotations

import re
from enum import StrEnum

from jarvis.core.intents import normalizar_comando


class ComandoAtivacao(StrEnum):
    DORMIR = "dormir"
    DESLIGAR_ESCUTA = "desligar_escuta"
    ACORDAR = "acordar"


_REGRAS: list[tuple[ComandoAtivacao, re.Pattern[str]]] = [
    (
        ComandoAtivacao.DESLIGAR_ESCUTA,
        re.compile(
            r"^(?:pode )?(?:desliga|desligar|desligue) (?:a )?(?:escuta|o microfone)"
            r"|^para de (?:me )?(?:ouvir|escutar)$"
        ),
    ),
    (
        ComandoAtivacao.DORMIR,
        re.compile(
            r"^(?:pode )?(?:ir )?(?:descansar|dormir)(?: um pouco)?$"
            r"|^(?:vai|va) (?:descansar|dormir)(?: um pouco)?$"
            r"|^(?:modo )?(?:descanso|dormir|soneca)$"
            r"|^(?:pode )?(?:se )?(?:desativar|desativa|desative)$|^dorme$|^descansa$"
        ),
    ),
    (
        ComandoAtivacao.ACORDAR,
        re.compile(
            r"^(?:pode )?(?:acorda|acordar|acorde|ativar|ativa|ative|voltar|volta|volte)$"
            r"|^(?:estou de volta|voltei|bom dia|hora de trabalhar)$"
        ),
    ),
]


def detectar_comando_ativacao(
    texto: str, nome_assistente: str = "jarvis"
) -> ComandoAtivacao | None:
    comando = normalizar_comando(texto, nome_assistente)
    for tipo, regra in _REGRAS:
        if regra.search(comando):
            return tipo
    return None
