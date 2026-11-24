"""Reconhecimento de fala (STT) local com faster-whisper.

Roda na CPU: o faster-whisper usa CTranslate2, que só acelera em GPU
NVIDIA (CUDA). Na RX 7600 não há aceleração, então usamos o modelo
`small` quantizado em int8, que é o equilíbrio entre precisão e tempo
no i5-12400. Nenhum áudio sai do computador.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import numpy as np

from jarvis.config import STTCfg

log = logging.getLogger(__name__)

# O Whisper foi treinado com muitas legendas de vídeo e, diante de ruído ou
# silêncio, às vezes "alucina" frases típicas de fim de vídeo.
_ALUCINACOES = (
    "legendas pela comunidade",
    "amara.org",
    "obrigado por assistir",
    "inscreva-se",
    "legendado por",
    "transcrição e legendas",
)

# Ajuda o modelo a escrever o nome do assistente e o vocabulário de comandos.
_PROMPT_INICIAL = "{nome}, abre o YouTube. Que horas são? Pesquisa no Google. Clima em Içara."


def limpar_transcricao(texto: str) -> str:
    """Remove alucinações conhecidas, espaços extras e frases só de pontuação."""
    texto = " ".join(texto.split())
    minusculo = texto.casefold()
    if any(trecho in minusculo for trecho in _ALUCINACOES):
        return ""
    if not re.search(r"\w", texto):
        return ""
    return texto


class TranscritorWhisper:
    def __init__(self, cfg: STTCfg, pasta_modelos: Path, nome: str = "Jarvis") -> None:
        self.cfg = cfg
        # O nome do assistente na dica ajuda o Whisper a escrevê-lo certo.
        self.prompt_inicial = _PROMPT_INICIAL.format(nome=nome)
        self.pasta = pasta_modelos / "whisper"
        self._modelo: Any = None

    @property
    def carregado(self) -> bool:
        return self._modelo is not None

    def carregar(self) -> None:
        """Carrega o modelo (na primeira vez, baixa ~480 MB do Hugging Face)."""
        if self._modelo is not None:
            return
        # Sem modo desenvolvedor o Windows não cria symlinks; o cache funciona
        # assim mesmo, então o aviso do Hugging Face é só ruído no terminal.
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from faster_whisper import WhisperModel

        inicio = time.perf_counter()
        self.pasta.mkdir(parents=True, exist_ok=True)
        self._modelo = WhisperModel(
            self.cfg.modelo,
            device=self.cfg.dispositivo,
            compute_type=self.cfg.computacao,
            cpu_threads=self.cfg.threads,
            download_root=str(self.pasta),
        )
        log.info("Whisper %s carregado em %.1f s", self.cfg.modelo, time.perf_counter() - inicio)

    def descarregar(self) -> None:
        """Solta o modelo da memória (~330 MB). Recarrega sozinho no próximo uso (~1,5 s)."""
        self._modelo = None

    async def carregar_async(self) -> None:
        await asyncio.to_thread(self.carregar)

    def transcrever_sync(self, audio: np.ndarray, vocabulario: str | None = None) -> str:
        """`vocabulario`: palavras esperadas agora (ex.: num jogo), usadas como dica.

        O Whisper erra muito palavras soltas ("tesoura", "letra bê"); o prompt
        inicial com o vocabulário do momento puxa o reconhecimento para elas.
        """
        self.carregar()
        segmentos, _info = self._modelo.transcribe(
            audio.astype(np.float32),
            language=self.cfg.idioma,
            beam_size=self.cfg.beam_size,
            # O VAD já cortou a frase; não precisa de outro aqui.
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            initial_prompt=vocabulario or self.prompt_inicial,
        )
        return limpar_transcricao(" ".join(s.text for s in segmentos))

    async def transcrever(self, audio: np.ndarray, vocabulario: str | None = None) -> str:
        return await asyncio.to_thread(self.transcrever_sync, audio, vocabulario)
