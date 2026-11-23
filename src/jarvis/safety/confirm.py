"""Confirmação de ações sensíveis.

Regra: só um "sim" explícito confirma. Qualquer outra resposta (incluindo
silêncio, timeout ou algo que o STT entendeu errado) cancela. Errar para o
lado do "não" é o comportamento seguro para desligar o PC, fechar apps etc.

Na F1 a confirmação é pelo terminal; a versão por voz entra na F2/F4.
"""

from __future__ import annotations

import asyncio

from jarvis.core.intents import normalizar_comando

_RESPOSTAS_SIM = {
    "sim",
    "s",
    "confirmo",
    "confirma",
    "pode",
    "pode sim",
    "sim pode",
    "sim confirmo",
    "pode fazer",
    "isso",
}


def eh_confirmacao(resposta: str | None) -> bool:
    if not resposta:
        return False
    return normalizar_comando(resposta) in _RESPOSTAS_SIM


async def confirmar_por_texto(pergunta: str) -> bool:
    resposta = await asyncio.to_thread(input, f"{pergunta} (sim/não) ")
    return eh_confirmacao(resposta)
