"""Wake word "Hey Jarvis" com openWakeWord (local, sem chave).

O modelo pré-treinado `hey_jarvis` foi treinado em inglês, mas funciona
com sotaque brasileiro. Nos testes com vozes sintéticas a nota variou
bastante de voz para voz, por isso o limiar é configurável e existe o
`--testar-wake-word` para calibrar com a SUA voz.

O openWakeWord processa quadros de 1280 amostras (80 ms a 16 kHz, int16);
o microfone entrega blocos de 512 (o tamanho do Silero). Aqui juntamos os
blocos num buffer e consumimos de 1280 em 1280.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

QUADRO = 1280


def garantir_modelos(pasta: Path, modelo: str) -> Path:
    """Baixa (uma vez, ~5 MB) o modelo da wake word e os modelos de base."""
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos = list(pasta.glob(f"{modelo}*.onnx"))
    base = [pasta / "melspectrogram.onnx", pasta / "embedding_model.onnx"]
    if not arquivos or not all(b.exists() for b in base):
        from openwakeword.utils import download_models

        log.info("Baixando o modelo da wake word '%s'", modelo)
        download_models([modelo], target_directory=str(pasta))
        arquivos = list(pasta.glob(f"{modelo}*.onnx"))
    if not arquivos:
        raise FileNotFoundError(f"Modelo de wake word '{modelo}' não encontrado em {pasta}")
    return sorted(arquivos)[-1]


def criar_modelo_openwakeword(pasta: Path, modelo: str) -> Any:
    from openwakeword.model import Model

    arquivo = garantir_modelos(pasta, modelo)
    return Model(
        wakeword_models=[str(arquivo)],
        inference_framework="onnx",
        melspec_model_path=str(pasta / "melspectrogram.onnx"),
        embedding_model_path=str(pasta / "embedding_model.onnx"),
    )


class DetectorWakeWord:
    def __init__(self, modelo: Any, limiar: float = 0.5) -> None:
        """`modelo` precisa ter `predict(quadro_int16) -> dict` e `reset()`."""
        self._modelo = modelo
        self.limiar = limiar
        self._buffer = np.zeros(0, dtype=np.int16)
        self.ultima_nota = 0.0

    def alimentar(self, bloco: np.ndarray) -> float:
        """Recebe áudio float32 a 16 kHz e devolve a maior nota dos quadros completos."""
        pcm = (np.clip(bloco, -1.0, 1.0) * 32767).astype(np.int16)
        self._buffer = np.concatenate([self._buffer, pcm])
        nota = 0.0
        while self._buffer.size >= QUADRO:
            quadro, self._buffer = self._buffer[:QUADRO], self._buffer[QUADRO:]
            notas = self._modelo.predict(quadro)
            nota = max(nota, max(notas.values(), default=0.0))
        self.ultima_nota = nota
        return nota

    def detectou(self, nota: float) -> bool:
        return nota >= self.limiar

    def reiniciar(self) -> None:
        """Zera o histórico do modelo (evita disparar de novo com o mesmo áudio)."""
        self._modelo.reset()
        self._buffer = np.zeros(0, dtype=np.int16)
        self.ultima_nota = 0.0
