"""Captura do microfone e gravação de uma frase até o silêncio.

O callback do `sounddevice` roda numa thread de áudio; ele só copia o bloco
e entrega ao loop asyncio. Todo o processamento (VAD) acontece no loop,
então a thread de áudio nunca atrasa e não há perda de amostras.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque

import numpy as np
import sounddevice as sd

from jarvis.audio.vad import TAMANHO_BLOCO, TAXA, DetectorFala, EventoFala, SileroVAD
from jarvis.config import VADCfg

log = logging.getLogger(__name__)


class MicrofoneIndisponivel(Exception):
    pass


class Microfone:
    def __init__(self, dispositivo: int | None = None) -> None:
        self.dispositivo = dispositivo

    def testar(self) -> None:
        """Abre e fecha o microfone para falhar cedo (sem mic, mic ocupado...)."""
        try:
            with sd.InputStream(
                samplerate=TAXA, channels=1, dtype="float32", device=self.dispositivo
            ):
                pass
        except (sd.PortAudioError, ValueError) as erro:
            raise MicrofoneIndisponivel(str(erro)) from erro

    async def gravar_frase(
        self,
        vad: SileroVAD,
        cfg: VADCfg,
        encerrar: asyncio.Event | None = None,
    ) -> np.ndarray | None:
        """Grava do início da fala até o silêncio. None = ninguém falou.

        `encerrar` permite terminar antes (ex.: apertar o atalho de novo);
        o que já foi falado é aproveitado.
        """
        loop = asyncio.get_running_loop()
        fila: asyncio.Queue[np.ndarray] = asyncio.Queue()

        def ao_receber(dados: np.ndarray, _frames: int, _tempo: object, status: object) -> None:
            if status:
                log.debug("Status do microfone: %s", status)
            loop.call_soon_threadsafe(fila.put_nowait, dados[:, 0].copy())

        vad.reiniciar()
        detector = DetectorFala(
            limiar=cfg.limiar,
            silencio_fim_ms=cfg.silencio_fim_ms,
            fala_minima_ms=cfg.fala_minima_ms,
            espera_inicio_s=cfg.espera_inicio_s,
            max_frase_s=cfg.max_frase_s,
        )
        blocos_pre = max(1, int(cfg.pre_roll_ms / (TAMANHO_BLOCO / TAXA * 1000)))
        antes_da_fala: deque[np.ndarray] = deque(maxlen=blocos_pre)
        gravado: list[np.ndarray] = []

        try:
            fluxo = sd.InputStream(
                samplerate=TAXA,
                blocksize=TAMANHO_BLOCO,
                channels=1,
                dtype="float32",
                device=self.dispositivo,
                callback=ao_receber,
            )
        except (sd.PortAudioError, ValueError) as erro:
            raise MicrofoneIndisponivel(str(erro)) from erro

        with fluxo:
            while True:
                bloco = await _proximo_bloco(fila, encerrar)
                if bloco is None:  # pediram para encerrar
                    break
                evento = detector.processar(vad.probabilidade(bloco))
                if detector.falando:
                    if evento is EventoFala.INICIO:
                        gravado.extend(antes_da_fala)
                    gravado.append(bloco)
                else:
                    antes_da_fala.append(bloco)
                if evento in (EventoFala.FIM, EventoFala.LIMITE, EventoFala.SEM_FALA):
                    log.debug("Gravação encerrada: %s", evento)
                    break

        if not detector.falando or not gravado:
            return None
        return np.concatenate(gravado)


async def _proximo_bloco(
    fila: asyncio.Queue[np.ndarray], encerrar: asyncio.Event | None
) -> np.ndarray | None:
    if encerrar is None:
        return await fila.get()
    if encerrar.is_set():
        return None
    pegar = asyncio.ensure_future(fila.get())
    esperar = asyncio.ensure_future(encerrar.wait())
    feitos, pendentes = await asyncio.wait({pegar, esperar}, return_when=asyncio.FIRST_COMPLETED)
    for tarefa in pendentes:
        tarefa.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tarefa
    if pegar in feitos:
        return pegar.result()
    return None
