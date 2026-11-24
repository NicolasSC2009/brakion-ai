"""Reprodução contínua e interrompível.

Um único fluxo de saída fica aberto a sessão toda e toca o que estiver na
fila (silêncio quando vazia). Assim as frases saem coladas umas nas outras,
sem o clique e o atraso de abrir o dispositivo a cada frase, e `parar()`
corta o som no próximo bloco (~20 ms), que é o que o barge-in da F3 precisa.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd

TAXA_SAIDA = 24_000  # taxa nativa do edge-tts; o Piper é convertido para ela


class Reprodutor:
    def __init__(self, dispositivo: int | None = None, taxa: int = TAXA_SAIDA) -> None:
        self.taxa = taxa
        self._dispositivo = dispositivo
        self._fila: deque[np.ndarray] = deque()
        self._posicao = 0
        self._trava = threading.Lock()
        self._vazio = threading.Event()
        self._vazio.set()
        self._fluxo: sd.OutputStream | None = None
        # (instante, RMS) de cada bloco tocado: referência para o portão de eco.
        self._energias: deque[tuple[float, float]] = deque(maxlen=100)
        self._relogio = time.monotonic

    def iniciar(self) -> None:
        self._fluxo = sd.OutputStream(
            samplerate=self.taxa,
            channels=1,
            dtype="float32",
            device=self._dispositivo,
            blocksize=480,  # 20 ms
            callback=self._preencher,
        )
        self._fluxo.start()

    def fechar(self) -> None:
        if self._fluxo is not None:
            self._fluxo.close()
            self._fluxo = None

    @property
    def tocando(self) -> bool:
        return not self._vazio.is_set()

    def enfileirar(self, audio: np.ndarray) -> None:
        if audio.size == 0:
            return
        with self._trava:
            self._fila.append(np.asarray(audio, dtype=np.float32).reshape(-1))
            self._vazio.clear()

    def parar(self) -> None:
        """Descarta tudo o que falta tocar."""
        with self._trava:
            self._fila.clear()
            self._posicao = 0
            self._vazio.set()

    def energia_recente(self, janela_s: float = 0.3) -> float:
        """Maior RMS tocado na janela (cobre a latência até o microfone e a reverberação)."""
        limite = self._relogio() - janela_s
        with self._trava:
            return max((rms for t, rms in self._energias if t >= limite), default=0.0)

    async def aguardar(self) -> None:
        """Espera a fila esvaziar (ou `parar()` ser chamado)."""
        await asyncio.to_thread(self._vazio.wait)

    def _preencher(self, saida: np.ndarray, frames: int, _tempo: object, _status: object) -> None:
        """Callback da thread de áudio: copia o próximo pedaço da fila."""
        destino = saida[:, 0]
        escritos = 0
        with self._trava:
            while escritos < frames and self._fila:
                atual = self._fila[0]
                n = min(frames - escritos, atual.size - self._posicao)
                destino[escritos : escritos + n] = atual[self._posicao : self._posicao + n]
                escritos += n
                self._posicao += n
                if self._posicao >= atual.size:
                    self._fila.popleft()
                    self._posicao = 0
            destino[escritos:] = 0
            if not self._fila:
                self._vazio.set()
            rms = float(np.sqrt(np.mean(destino * destino))) if frames else 0.0
            self._energias.append((self._relogio(), rms))
