"""Síntese de fala: edge-tts (online) com Piper (offline) de reserva.

- edge-tts: vozes neurais da Microsoft, grátis, sem chave; precisa de internet.
  O texto vai para o serviço da Microsoft.
- Piper: roda 100% local; voz um pouco menos natural.

Se o edge-tts falhar (sem internet, timeout), o Piper assume e o edge-tts
fica "em descanso" por um minuto, para não esperar o timeout a cada frase.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from scipy import signal

from jarvis.audio.effects import aplicar_efeito
from jarvis.audio.playback import TAXA_SAIDA
from jarvis.config import TTSCfg

log = logging.getLogger(__name__)

URL_VOZES_PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


class TTSIndisponivel(Exception):
    pass


class Sintetizador(Protocol):
    nome: str

    def disponivel(self) -> bool: ...

    async def sintetizar(self, texto: str) -> np.ndarray: ...


_MARKDOWN = re.compile(r"[*_`#>|~]+")
_URL = re.compile(r"https?://\S+")


def limpar_para_fala(texto: str) -> str:
    """Tira o que não deve ser lido em voz alta (markdown, URLs, emojis)."""
    texto = _URL.sub("", texto)
    texto = _MARKDOWN.sub("", texto)
    # Alguns modelos (gpt-oss) usam hífens Unicode: "arco‑íris" com U+2011.
    texto = texto.replace("‐", "-").replace("‑", "-")
    # Emojis e símbolos fora do plano básico.
    texto = "".join(c for c in texto if ord(c) < 0x2600 or c in "…–—")
    return " ".join(texto.split())


def reamostrar(audio: np.ndarray, de: int, para: int) -> np.ndarray:
    if de == para:
        return audio.astype(np.float32)
    divisor = np.gcd(de, para)
    return signal.resample_poly(audio, para // divisor, de // divisor).astype(np.float32)


class SintetizadorEdge:
    nome = "edge"

    def __init__(self, cfg: TTSCfg) -> None:
        self.cfg = cfg

    def disponivel(self) -> bool:
        return True

    async def sintetizar(self, texto: str) -> np.ndarray:
        import edge_tts
        import miniaudio

        comunicador = edge_tts.Communicate(
            texto, self.cfg.voz, rate=self.cfg.velocidade, pitch=self.cfg.tom
        )
        mp3 = bytearray()
        async for pedaco in comunicador.stream():
            if pedaco["type"] == "audio":
                mp3.extend(pedaco["data"])
        if not mp3:
            raise TTSIndisponivel("edge-tts não devolveu áudio")
        decodificado = miniaudio.decode(
            bytes(mp3),
            output_format=miniaudio.SampleFormat.FLOAT32,
            nchannels=1,
            sample_rate=TAXA_SAIDA,
        )
        return np.asarray(decodificado.samples, dtype=np.float32)


class SintetizadorPiper:
    nome = "piper"

    def __init__(self, cfg: TTSCfg, pasta_modelos: Path) -> None:
        self.cfg = cfg
        self.arquivo = pasta_modelos / "piper" / f"{cfg.voz_offline}.onnx"
        self._voz: Any = None

    def disponivel(self) -> bool:
        return self.arquivo.exists() and self.arquivo.with_suffix(".onnx.json").exists()

    def _carregar(self) -> Any:
        if self._voz is None:
            from piper import PiperVoice

            self._voz = PiperVoice.load(self.arquivo)
        return self._voz

    def _sintetizar_sync(self, texto: str) -> np.ndarray:
        from piper import SynthesisConfig

        voz = self._carregar()
        pedacos = list(voz.synthesize(texto, SynthesisConfig(length_scale=1.05)))
        if not pedacos:
            return np.zeros(0, dtype=np.float32)
        audio = np.concatenate([p.audio_float_array for p in pedacos])
        return reamostrar(audio, pedacos[0].sample_rate, TAXA_SAIDA)

    async def sintetizar(self, texto: str) -> np.ndarray:
        return await asyncio.to_thread(self._sintetizar_sync, texto)


class TTSComFallback:
    """Tenta o online primeiro; se falhar, usa o offline e aplica o efeito."""

    DESCANSO_S = 60.0

    def __init__(
        self,
        cfg: TTSCfg,
        online: Sintetizador,
        offline: Sintetizador,
        relogio: Any = time.monotonic,
    ) -> None:
        self.cfg = cfg
        self.online = online
        self.offline = offline
        self._relogio = relogio
        self._online_volta_em = 0.0
        self.ultimo_motor: str | None = None

    async def sintetizar(self, texto: str) -> np.ndarray:
        texto = limpar_para_fala(texto)
        if not texto:
            return np.zeros(0, dtype=np.float32)
        audio = await self._sintetizar_bruto(texto)
        return aplicar_efeito(audio, TAXA_SAIDA, self.cfg.efeito)

    async def _sintetizar_bruto(self, texto: str) -> np.ndarray:
        if self._relogio() >= self._online_volta_em:
            try:
                audio = await asyncio.wait_for(
                    self.online.sintetizar(texto), timeout=self.cfg.timeout_online_s
                )
                self.ultimo_motor = self.online.nome
                return audio
            except Exception as erro:
                log.warning("TTS online falhou (%s); usando o offline", type(erro).__name__)
                self._online_volta_em = self._relogio() + self.DESCANSO_S
        if not self.offline.disponivel():
            raise TTSIndisponivel("Sem internet e sem voz offline instalada.")
        audio = await self.offline.sintetizar(texto)
        self.ultimo_motor = self.offline.nome
        return audio


def baixar_voz_piper(nome: str, pasta_modelos: Path) -> Path:
    """Baixa a voz do Piper (~60 MB) do repositório oficial no Hugging Face."""
    import httpx

    idioma, locutor, qualidade = nome.split("-")
    familia = idioma.split("_")[0]
    destino = pasta_modelos / "piper"
    destino.mkdir(parents=True, exist_ok=True)
    for sufixo in (".onnx", ".onnx.json"):
        arquivo = destino / f"{nome}{sufixo}"
        if arquivo.exists():
            continue
        url = f"{URL_VOZES_PIPER}/{familia}/{idioma}/{locutor}/{qualidade}/{nome}{sufixo}"
        temporario = arquivo.with_suffix(arquivo.suffix + ".parcial")
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as resposta:
            resposta.raise_for_status()
            with temporario.open("wb") as saida:
                for bloco in resposta.iter_bytes():
                    saida.write(bloco)
        temporario.replace(arquivo)
    return destino / f"{nome}.onnx"
