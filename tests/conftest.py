"""Fixtures compartilhadas: config sem .env real e LLM falso."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import pytest

from jarvis.brain.llm import Evento
from jarvis.config import Config, Segredos
from jarvis.skills.registry import descobrir_skills

descobrir_skills()


@pytest.fixture
def cfg() -> Config:
    config = Config.model_validate(
        {
            "web": {
                "favoritos": {"youtube": "https://www.youtube.com", "github": "https://github.com"}
            },
        }
    )
    # _env_file=None: nunca ler o .env de verdade nos testes.
    config.segredos = Segredos(_env_file=None)
    return config


@pytest.fixture
def agora_fixo() -> datetime:
    return datetime(2026, 11, 23, 14, 35)


class ProvedorFalso:
    """Provedor de LLM roteirizado: cada chamada consome a próxima resposta da fila.

    Cada item da fila é uma lista de eventos ou uma exceção a ser lançada.
    """

    def __init__(self, nome: str, roteiro: list[Any], disponivel: bool = True) -> None:
        self.nome = nome
        self.roteiro = list(roteiro)
        self._disponivel = disponivel
        self.chamadas: list[list[dict[str, Any]]] = []

    def disponivel(self) -> bool:
        return self._disponivel

    async def stream(
        self, mensagens: list[dict[str, Any]], ferramentas: list[dict[str, Any]]
    ) -> AsyncIterator[Evento]:
        self.chamadas.append(mensagens)
        item = self.roteiro.pop(0)
        if isinstance(item, Exception):
            raise item
        for evento in item:
            if isinstance(evento, Exception):
                raise evento
            yield evento


async def sem_espera(_: float) -> None:
    return None
