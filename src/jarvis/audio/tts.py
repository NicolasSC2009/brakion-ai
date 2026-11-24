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
import threading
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

    def descarregar(self) -> None:
        self._voz = None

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


URL_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
ARQUIVOS_KOKORO = ("kokoro-v1.0.onnx", "voices-v1.0.bin")


def interpretar_voz_kokoro(texto: str) -> list[tuple[str, float]]:
    """'pm_santa' → [('pm_santa', 1.0)]; 'pm_alex*0.6+bm_george*0.4' → mistura."""
    partes: list[tuple[str, float]] = []
    for pedaco in texto.split("+"):
        nome, _, peso = pedaco.strip().partition("*")
        partes.append((nome.strip(), float(peso) if peso else 1.0))
    return partes


class SintetizadorKokoro:
    """Kokoro-82M em ONNX: voz neural que roda na CPU, sem internet e sem cota.

    Nos testes desta máquina gera ~10 s de fala em ~3 s. O fonemizador
    (espeak) não é seguro entre threads, então as sínteses passam por uma trava.
    """

    nome = "kokoro"

    def __init__(self, cfg: TTSCfg, pasta_modelos: Path) -> None:
        self.cfg = cfg
        self.pasta = pasta_modelos / "kokoro"
        self._kokoro: Any = None
        self._estilo: Any = None
        self._trava = threading.Lock()

    def disponivel(self) -> bool:
        return all((self.pasta / a).exists() for a in ARQUIVOS_KOKORO)

    def _carregar(self) -> None:
        if self._kokoro is not None:
            return
        from kokoro_onnx import Kokoro

        self._kokoro = Kokoro(
            str(self.pasta / ARQUIVOS_KOKORO[0]), str(self.pasta / ARQUIVOS_KOKORO[1])
        )
        partes = interpretar_voz_kokoro(self.cfg.voz_kokoro)
        if len(partes) == 1 and partes[0][1] == 1.0:
            self._estilo = partes[0][0]
        else:
            self._estilo = sum(peso * self._kokoro.get_voice_style(nome) for nome, peso in partes)

    def descarregar(self) -> None:
        """Solta o modelo da memória (~420 MB). Recarrega sozinho na próxima fala."""
        with self._trava:
            self._kokoro = None
            self._estilo = None

    def _sintetizar_sync(self, texto: str) -> np.ndarray:
        with self._trava:
            self._carregar()
            audio, taxa = self._kokoro.create(
                texto, voice=self._estilo, speed=self.cfg.velocidade_kokoro, lang="pt-br"
            )
        return reamostrar(np.asarray(audio, dtype=np.float32), taxa, TAXA_SAIDA)

    async def sintetizar(self, texto: str) -> np.ndarray:
        return await asyncio.to_thread(self._sintetizar_sync, texto)


def baixar_kokoro(pasta_modelos: Path) -> Path:
    """Baixa o modelo do Kokoro (~350 MB) do repositório oficial do kokoro-onnx."""
    import httpx

    destino = pasta_modelos / "kokoro"
    destino.mkdir(parents=True, exist_ok=True)
    for nome in ARQUIVOS_KOKORO:
        arquivo = destino / nome
        if arquivo.exists():
            continue
        temporario = arquivo.with_suffix(arquivo.suffix + ".parcial")
        with httpx.stream("GET", f"{URL_KOKORO}/{nome}", follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            with temporario.open("wb") as saida:
                for bloco in r.iter_bytes(1 << 20):
                    saida.write(bloco)
        temporario.replace(arquivo)
    return destino


class TTSComFallback:
    """Tenta o motor principal; se falhar (ou não estiver instalado), usa a reserva.

    Depois de uma falha, o principal "descansa" um minuto, para não esperar o
    timeout a cada frase (ex.: edge-tts sem internet).
    """

    DESCANSO_S = 60.0

    def __init__(
        self,
        cfg: TTSCfg,
        principal: Sintetizador,
        reserva: Sintetizador,
        relogio: Any = time.monotonic,
    ) -> None:
        self.cfg = cfg
        self.principal = principal
        self.reserva = reserva
        self._relogio = relogio
        self._principal_volta_em = 0.0
        self.ultimo_motor: str | None = None

    def descarregar(self) -> None:
        for motor in (self.principal, self.reserva):
            if hasattr(motor, "descarregar"):
                motor.descarregar()

    async def sintetizar(self, texto: str) -> np.ndarray:
        texto = limpar_para_fala(texto)
        if not texto:
            return np.zeros(0, dtype=np.float32)
        audio = await self._sintetizar_bruto(texto)
        return aplicar_efeito(audio, TAXA_SAIDA, self.cfg.efeito)

    async def _sintetizar_bruto(self, texto: str) -> np.ndarray:
        if self._relogio() >= self._principal_volta_em and self.principal.disponivel():
            try:
                audio = await asyncio.wait_for(
                    self.principal.sintetizar(texto), timeout=self.cfg.timeout_online_s
                )
                self.ultimo_motor = self.principal.nome
                return audio
            except Exception as erro:
                log.warning(
                    "Voz %s falhou (%s); usando %s",
                    self.principal.nome,
                    type(erro).__name__,
                    self.reserva.nome,
                )
                self._principal_volta_em = self._relogio() + self.DESCANSO_S
        if not self.reserva.disponivel():
            raise TTSIndisponivel(
                "Nenhuma voz disponível (principal falhou e reserva não instalada)."
            )
        audio = await self.reserva.sintetizar(texto)
        self.ultimo_motor = self.reserva.nome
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
