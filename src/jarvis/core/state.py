"""Máquina de estados do assistente.

Dois eixos independentes:

- `Ativacao` (o modo geral, escolhido por você):
    ATIVO     → ouve a wake word e o atalho, responde normalmente;
    DORMINDO  → microfone aberto, mas só aceita "Hey Jarvis, acorda" (tudo local);
    DESLIGADO → microfone FECHADO; só volta pelo atalho (ou pela bandeja, na F7).

- `Estado` (o que ele está fazendo agora, dentro do modo ATIVO):
    OCIOSO → OUVINDO → PENSANDO → FALANDO → OCIOSO

As transições permitidas ficam numa tabela, então um bug que tente pular
etapas (ex.: FALANDO sem ter ouvido) aparece no log em vez de virar um
comportamento estranho. Os observadores (`ao_mudar`) servem para o HUD da F7.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from enum import StrEnum

log = logging.getLogger(__name__)


class Estado(StrEnum):
    OCIOSO = "ocioso"
    OUVINDO = "ouvindo"
    PENSANDO = "pensando"
    FALANDO = "falando"


class Ativacao(StrEnum):
    ATIVO = "ativo"
    DORMINDO = "dormindo"
    DESLIGADO = "desligado"


TRANSICOES: dict[Estado, frozenset[Estado]] = {
    # FALANDO direto do ocioso: saudação e avisos (lembretes, na F4).
    Estado.OCIOSO: frozenset({Estado.OUVINDO, Estado.FALANDO}),
    # OCIOSO: ninguém falou depois da wake word.
    Estado.OUVINDO: frozenset({Estado.PENSANDO, Estado.OCIOSO}),
    # OUVINDO: confirmação por voz no meio de uma ação.
    Estado.PENSANDO: frozenset({Estado.FALANDO, Estado.OUVINDO, Estado.OCIOSO}),
    # OUVINDO: barge-in ou confirmação; PENSANDO: nova rodada de ferramentas.
    Estado.FALANDO: frozenset({Estado.OCIOSO, Estado.OUVINDO, Estado.PENSANDO}),
}


class TransicaoInvalida(Exception):
    pass


Observador = Callable[[Estado, Ativacao], None]


class MaquinaEstados:
    def __init__(self) -> None:
        self.estado = Estado.OCIOSO
        self.ativacao = Ativacao.ATIVO
        self._observadores: list[Observador] = []

    def ao_mudar(self, observador: Observador) -> None:
        self._observadores.append(observador)

    def pode(self, novo: Estado) -> bool:
        return novo == self.estado or novo in TRANSICOES[self.estado]

    def mudar(self, novo: Estado) -> None:
        if novo == self.estado:
            return
        if novo not in TRANSICOES[self.estado]:
            raise TransicaoInvalida(f"{self.estado} → {novo}")
        log.debug("Estado: %s → %s", self.estado, novo)
        self.estado = novo
        self._avisar()

    def mudar_ativacao(self, nova: Ativacao) -> None:
        """Trocar o modo sempre volta o estado para OCIOSO."""
        if nova == self.ativacao:
            return
        log.info("Ativação: %s → %s", self.ativacao, nova)
        self.ativacao = nova
        self.estado = Estado.OCIOSO
        self._avisar()

    def _avisar(self) -> None:
        for observador in self._observadores:
            try:
                observador(self.estado, self.ativacao)
            except Exception:
                log.exception("Observador de estado falhou")
