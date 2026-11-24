"""Microfone contínuo com vários "assinantes".

Na F3 o microfone fica aberto o tempo todo (exceto no modo DESLIGADO), e
três partes precisam do mesmo áudio ao mesmo tempo: a wake word, o
barge-in e a gravação da frase. Em vez de abrir o dispositivo três vezes,
um único fluxo entrega cada bloco a todas as filas assinantes.

O callback do `sounddevice` roda numa thread de áudio; ele só copia o bloco
e agenda a distribuição no loop asyncio (`call_soon_threadsafe`). Todo o
processamento acontece no loop, então a thread de áudio nunca atrasa.

Cada bloco leva um número sequencial. Isso permite juntar áudio "de antes"
(ex.: o começo da sua frase no barge-in) com o áudio ao vivo sem duplicar
nem perder blocos.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import Iterable

import numpy as np
import sounddevice as sd

from jarvis.audio.vad import TAMANHO_BLOCO, TAXA, DetectorFala, EventoFala
from jarvis.config import VADCfg

log = logging.getLogger(__name__)

Bloco = tuple[int, np.ndarray]  # (número sequencial, 512 amostras float32)
_TAMANHO_FILA = 400  # ~13 s de áudio; acima disso os blocos mais velhos são descartados


class MicrofoneIndisponivel(Exception):
    pass


class Microfone:
    def __init__(self, dispositivo: int | None = None) -> None:
        self.dispositivo = dispositivo
        self._fluxo: sd.InputStream | None = None
        self._assinantes: list[asyncio.Queue[Bloco]] = []
        self._contador = 0
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---------- ciclo de vida ----------

    def testar(self) -> None:
        """Abre e fecha o microfone para falhar cedo (sem mic, mic ocupado...)."""
        try:
            with sd.InputStream(
                samplerate=TAXA, channels=1, dtype="float32", device=self.dispositivo
            ):
                pass
        except (sd.PortAudioError, ValueError) as erro:
            raise MicrofoneIndisponivel(str(erro)) from erro

    @property
    def aberto(self) -> bool:
        return self._fluxo is not None

    def abrir(self) -> None:
        if self._fluxo is not None:
            return
        self._loop = asyncio.get_running_loop()
        loop = self._loop

        def ao_receber(dados: np.ndarray, _frames: int, _tempo: object, status: object) -> None:
            if status:
                log.debug("Status do microfone: %s", status)
            loop.call_soon_threadsafe(self.distribuir, dados[:, 0].copy())

        try:
            self._fluxo = sd.InputStream(
                samplerate=TAXA,
                blocksize=TAMANHO_BLOCO,
                channels=1,
                dtype="float32",
                device=self.dispositivo,
                callback=ao_receber,
            )
            self._fluxo.start()
        except (sd.PortAudioError, ValueError) as erro:
            self._fluxo = None
            raise MicrofoneIndisponivel(str(erro)) from erro
        log.info("Microfone aberto")

    def fechar(self) -> None:
        if self._fluxo is not None:
            self._fluxo.close()
            self._fluxo = None
            log.info("Microfone fechado")

    # ---------- distribuição ----------

    def assinar(self) -> asyncio.Queue[Bloco]:
        fila: asyncio.Queue[Bloco] = asyncio.Queue(maxsize=_TAMANHO_FILA)
        self._assinantes.append(fila)
        return fila

    def cancelar(self, fila: asyncio.Queue[Bloco]) -> None:
        with contextlib.suppress(ValueError):
            self._assinantes.remove(fila)

    def distribuir(self, bloco: np.ndarray) -> None:
        """Entrega um bloco a todos os assinantes (roda no loop asyncio)."""
        self._contador += 1
        item = (self._contador, bloco)
        for fila in self._assinantes:
            if fila.full():
                # Assinante atrasado: perde o bloco mais velho, nunca trava o áudio.
                fila.get_nowait()
            fila.put_nowait(item)

    # ---------- gravação de uma frase ----------

    async def gravar_frase(
        self,
        vad: object,
        cfg: VADCfg,
        encerrar: asyncio.Event | None = None,
        audio_inicial: Iterable[Bloco] = (),
    ) -> np.ndarray | None:
        """Grava do início da fala até o silêncio. None = ninguém falou.

        - `vad`: precisa ter `reiniciar()` e `probabilidade(bloco) -> float`.
        - `encerrar`: termina antes (ex.: atalho apertado de novo); o que já
          foi falado é aproveitado.
        - `audio_inicial`: blocos já capturados (ex.: o começo da frase que
          causou o barge-in), processados antes do áudio ao vivo.
        """
        fila = self.assinar()
        try:
            return await self._gravar(fila, vad, cfg, encerrar, list(audio_inicial))
        finally:
            self.cancelar(fila)

    async def _gravar(
        self,
        fila: asyncio.Queue[Bloco],
        vad: object,
        cfg: VADCfg,
        encerrar: asyncio.Event | None,
        inicial: list[Bloco],
    ) -> np.ndarray | None:
        vad.reiniciar()  # type: ignore[attr-defined]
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
        ultimo = inicial[-1][0] if inicial else -1
        pendentes = deque(inicial)

        while True:
            if pendentes:
                _, bloco = pendentes.popleft()
            else:
                item = await _proximo(fila, encerrar)
                if item is None:  # pediram para encerrar
                    break
                numero, bloco = item
                if numero <= ultimo:  # já veio no áudio inicial
                    continue
            evento = detector.processar(vad.probabilidade(bloco))  # type: ignore[attr-defined]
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


async def _proximo(fila: asyncio.Queue[Bloco], encerrar: asyncio.Event | None) -> Bloco | None:
    if encerrar is None:
        return await fila.get()
    if encerrar.is_set():
        # Mandaram encerrar: aproveita o que já chegou e só então para.
        return fila.get_nowait() if not fila.empty() else None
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
