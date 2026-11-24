"""Agendador de lembretes e timers.

Os lembretes ficam no SQLite, então sobrevivem a reinícios: ao abrir, o
Jarvis dispara na hora os que venceram enquanto ele estava fechado.

O laço dorme até o próximo vencimento (no máximo 30 s por vez, para
acompanhar mudanças de relógio e o PC voltando da suspensão) e acorda
antes se um lembrete novo for criado (`avisar_mudanca`).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from jarvis.core.db import Banco, Lembrete

log = logging.getLogger(__name__)

ESPERA_MAXIMA_S = 30.0


class Agendador:
    def __init__(
        self,
        banco: Banco,
        ao_disparar: Callable[[Lembrete, bool], Awaitable[None]] | None = None,
        agora: Callable[[], datetime] = datetime.now,
    ) -> None:
        """`ao_disparar(lembrete, atrasado)`; atrasado = venceu com o Jarvis fechado.

        Pode ser definido depois (`agendador.ao_disparar = ...`), quando quem
        avisa (a sessão de voz) é criado depois do agendador.
        """
        self.banco = banco
        self.ao_disparar = ao_disparar
        self._agora = agora
        self._mudou = asyncio.Event()
        self._inicio = agora()

    def avisar_mudanca(self) -> None:
        self._mudou.set()

    async def disparar_vencidos(self) -> int:
        """Dispara todos os lembretes vencidos; devolve quantos."""
        agora = self._agora()
        disparados = 0
        for lembrete in self.banco.pendentes():
            if lembrete.quando > agora:
                break
            if not self.banco.marcar_lembrete(lembrete.id, "disparado"):
                continue  # alguém cancelou no meio do caminho
            # Tolerância de 1 min: um lembrete que venceu agora não conta como atrasado.
            atrasado = (self._inicio - lembrete.quando).total_seconds() > 60
            if self.ao_disparar is None:
                log.warning("Lembrete %s venceu, mas ninguém está ouvindo", lembrete.id)
                continue
            try:
                await self.ao_disparar(lembrete, atrasado)
            except Exception:
                log.exception("Falha ao avisar o lembrete %s", lembrete.id)
            disparados += 1
        return disparados

    def segundos_ate_o_proximo(self) -> float:
        pendentes = self.banco.pendentes()
        if not pendentes:
            return ESPERA_MAXIMA_S
        falta = (pendentes[0].quando - self._agora()).total_seconds()
        return max(0.0, min(falta, ESPERA_MAXIMA_S))

    async def executar(self) -> None:
        while True:
            await self.disparar_vencidos()
            self._mudou.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._mudou.wait(), self.segundos_ate_o_proximo())
