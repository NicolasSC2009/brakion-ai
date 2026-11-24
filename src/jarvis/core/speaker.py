"""Falador: transforma o texto em streaming do LLM em fala contínua.

Pipeline em duas etapas concorrentes:

    LLM (pedaços) ──► DivisorFrases ──► fila de frases ──► TTS ──► Reprodutor

Enquanto a frase 1 toca, a frase 2 já está sendo sintetizada e o LLM já
está escrevendo a 3. É isso que faz a primeira palavra sair cedo mesmo em
respostas longas.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable

import numpy as np

from jarvis.audio.playback import Reprodutor
from jarvis.audio.tts import TTSComFallback, TTSIndisponivel
from jarvis.core.phrases import DivisorFrases

log = logging.getLogger(__name__)

_FIM = object()


class Falador:
    # Quantas frases podem estar sendo sintetizadas ao mesmo tempo.
    PARALELO = 2

    def __init__(self, tts: TTSComFallback, reprodutor: Reprodutor) -> None:
        self.tts = tts
        self.reprodutor = reprodutor
        self._interrompido = False
        self._sintetizando: asyncio.Task[None] | None = None

    @property
    def falando(self) -> bool:
        sintetizando = self._sintetizando is not None and not self._sintetizando.done()
        return sintetizando or self.reprodutor.tocando

    def interromper(self) -> None:
        """Cala na hora: descarta frases pendentes e o áudio na fila."""
        self._interrompido = True
        if self._sintetizando is not None:
            self._sintetizando.cancel()
        self.reprodutor.parar()

    async def falar(self, texto: str) -> None:
        async def unico() -> AsyncIterator[str]:
            yield texto

        await self.falar_stream(unico())

    def tocar_efeito(self, audio: np.ndarray) -> None:
        self.reprodutor.enfileirar(audio)

    async def falar_stream(
        self,
        pedacos: AsyncIterator[str],
        ao_texto: Callable[[str], None] | None = None,
        ao_primeiro_audio: Callable[[], None] | None = None,
    ) -> str:
        """Fala o texto conforme ele chega. Devolve o texto completo recebido."""
        self._interrompido = False
        # A fila guarda TAREFAS de síntese, na ordem das frases. Cada frase começa
        # a ser sintetizada assim que fica pronta (até `PARALELO` ao mesmo tempo),
        # mas o áudio é tocado na ordem: como o edge-tts tem ~1 s de custo fixo
        # por frase, sintetizar em paralelo elimina o buraco entre as frases.
        fila: asyncio.Queue[object] = asyncio.Queue()
        limite = asyncio.Semaphore(self.PARALELO)
        pendentes: set[asyncio.Task[np.ndarray | None]] = set()
        divisor = DivisorFrases()
        completo: list[str] = []

        async def sintetizar(frase: str) -> np.ndarray | None:
            async with limite:
                try:
                    return await self.tts.sintetizar(frase)
                except TTSIndisponivel:
                    log.error("Sem nenhuma voz disponível; resposta só em texto")
                    return None

        def agendar(frase: str) -> None:
            tarefa = asyncio.create_task(sintetizar(frase))
            pendentes.add(tarefa)
            tarefa.add_done_callback(pendentes.discard)
            fila.put_nowait(tarefa)

        async def tocar_em_ordem() -> None:
            primeiro = True
            while True:
                item = await fila.get()
                if item is _FIM:
                    return
                audio = await item  # type: ignore[misc]
                if self._interrompido:
                    return
                if audio is None or audio.size == 0:
                    continue
                if primeiro and ao_primeiro_audio:
                    ao_primeiro_audio()
                    primeiro = False
                self.reprodutor.enfileirar(audio)

        self._sintetizando = asyncio.create_task(tocar_em_ordem())
        try:
            async for pedaco in pedacos:
                completo.append(pedaco)
                if self._interrompido:
                    # Continua consumindo o LLM (para a troca ir completa para a
                    # memória), mas sem falar mais nada.
                    continue
                if ao_texto:
                    ao_texto(pedaco)
                for frase in divisor.alimentar(pedaco):
                    agendar(frase)
            if not self._interrompido:
                for frase in divisor.finalizar():
                    agendar(frase)
            fila.put_nowait(_FIM)
            with contextlib.suppress(asyncio.CancelledError):
                await self._sintetizando
            if not self._interrompido:
                await self.reprodutor.aguardar()
        finally:
            if not self._sintetizando.done():
                self._sintetizando.cancel()
            for tarefa in list(pendentes):
                tarefa.cancel()
        return "".join(completo)
