"""Reconhecimento de fala (STT): Whisper no PC ou o Whisper grande do Groq.

Local: o faster-whisper roda na CPU (o CTranslate2 só acelera em GPU NVIDIA;
na RX 7600 não há aceleração), com o modelo `small` em int8. Nenhum áudio sai do PC.

Groq (`stt.motor: groq`): o áudio da frase que você fala DEPOIS do "Hey Jarvis"
vai para o Groq; a wake word e a escuta contínua continuam no PC. Medido em nov/2026:
0,3-0,9 s contra 1,6-1,8 s do local, e acerta nomes como "DangerMap" e "Celesc"
(o local escreveu "de Anger Map"). Se o Groq falhar, o Whisper do PC assume.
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


def montar_prompt(nome: str, vocabulario: list[str]) -> str:
    """A dica fixa + as palavras que você configurou (ex.: nomes dos seus projetos)."""
    prompt = _PROMPT_INICIAL.format(nome=nome)
    if vocabulario:
        prompt += " " + ", ".join(vocabulario) + "."
    return prompt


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
        self.prompt_inicial = montar_prompt(nome, cfg.vocabulario)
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


# ----------------------------------------------------------- Whisper na nuvem (Groq)


def para_wav(audio: np.ndarray, taxa: int = 16000) -> bytes:
    """float32 em [-1, 1] → WAV mono 16 bits (o formato que a API aceita)."""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as arquivo:
        arquivo.setnchannels(1)
        arquivo.setsampwidth(2)
        arquivo.setframerate(taxa)
        arquivo.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return buffer.getvalue()


class TranscritorNuvem:
    """Whisper large-v3-turbo do Groq: grátis, ~0,3-0,9 s e acerta mais nomes próprios.

    Só recebe o áudio do que você fala DEPOIS do "Hey Jarvis" (ou do atalho).
    A wake word e a escuta contínua continuam 100% no PC.
    """

    nome = "groq"

    def __init__(
        self,
        base_url: str,
        chave: str | None,
        modelo: str,
        idioma: str,
        prompt: str,
        timeout_s: float,
        cliente: Any = None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/audio/transcriptions"
        self._chave = chave
        self.modelo = modelo
        self.idioma = idioma
        self.prompt = prompt
        self.timeout_s = timeout_s
        self._cliente = cliente

    def disponivel(self) -> bool:
        return bool(self._chave)

    async def transcrever(self, audio: np.ndarray, vocabulario: str | None = None) -> str:
        import httpx

        dados = {
            "model": self.modelo,
            "language": self.idioma,
            "prompt": vocabulario or self.prompt,
            "temperature": "0",
            "response_format": "json",
        }
        arquivos = {"file": ("fala.wav", para_wav(audio), "audio/wav")}
        cabecalhos = {"Authorization": f"Bearer {self._chave}"}
        if self._cliente is not None:
            resposta = await self._cliente.post(
                self.url, headers=cabecalhos, data=dados, files=arquivos
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_s) as cliente:
                resposta = await cliente.post(
                    self.url, headers=cabecalhos, data=dados, files=arquivos
                )
        resposta.raise_for_status()
        return limpar_transcricao(resposta.json().get("text", ""))


class STTComFallback:
    """Nuvem primeiro; se falhar (sem internet, limite, timeout), o Whisper do PC assume.

    Depois de uma falha a nuvem descansa um minuto, para não esperar o timeout a
    cada frase. O Whisper do PC só é carregado na memória quando é preciso.
    """

    DESCANSO_S = 60.0

    def __init__(self, nuvem: TranscritorNuvem, local: TranscritorWhisper, relogio=time.monotonic):
        self.nuvem = nuvem
        self.local = local
        self._relogio = relogio
        self._nuvem_volta_em = 0.0
        self.ultimo_motor: str | None = None

    def _usar_nuvem(self) -> bool:
        return self.nuvem.disponivel() and self._relogio() >= self._nuvem_volta_em

    @property
    def carregado(self) -> bool:
        return self.nuvem.disponivel() or self.local.carregado

    def carregar(self) -> None:
        if not self.nuvem.disponivel():
            self.local.carregar()

    async def carregar_async(self) -> None:
        await asyncio.to_thread(self.carregar)

    def descarregar(self) -> None:
        self.local.descarregar()

    async def transcrever(self, audio: np.ndarray, vocabulario: str | None = None) -> str:
        if self._usar_nuvem():
            try:
                texto = await asyncio.wait_for(
                    self.nuvem.transcrever(audio, vocabulario), timeout=self.nuvem.timeout_s
                )
                self.ultimo_motor = self.nuvem.nome
                return texto
            except Exception as erro:
                log.warning(
                    "Reconhecimento na nuvem falhou (%s); usando o Whisper do PC",
                    type(erro).__name__,
                )
                self._nuvem_volta_em = self._relogio() + self.DESCANSO_S
        texto = await self.local.transcrever(audio, vocabulario)
        self.ultimo_motor = "local"
        return texto
