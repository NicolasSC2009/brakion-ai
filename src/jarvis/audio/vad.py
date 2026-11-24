"""Detecção de voz (VAD) com o Silero v6 e detecção de fim de fala.

Usamos o modelo ONNX que já vem dentro do faster-whisper, rodando direto
no onnxruntime. O pacote oficial `silero-vad` puxaria o PyTorch (~200 MB)
só para isso.

O modelo é recorrente (LSTM): guardamos o estado (h, c) e os últimos 64
samples entre um bloco e outro, o que permite processar o áudio em tempo
real, bloco a bloco, com custo de fração de milissegundo por bloco.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import numpy as np

TAXA = 16_000
TAMANHO_BLOCO = 512  # 32 ms a 16 kHz: o tamanho que o Silero espera
_CONTEXTO = 64


class SileroVAD:
    def __init__(self, caminho: Path | None = None) -> None:
        import onnxruntime
        from faster_whisper.vad import get_assets_path

        opcoes = onnxruntime.SessionOptions()
        opcoes.inter_op_num_threads = 1
        opcoes.intra_op_num_threads = 1
        opcoes.log_severity_level = 4
        modelo = caminho or Path(get_assets_path()) / "silero_vad_v6.onnx"
        self._sessao = onnxruntime.InferenceSession(
            str(modelo), providers=["CPUExecutionProvider"], sess_options=opcoes
        )
        self.reiniciar()

    def reiniciar(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._contexto = np.zeros(_CONTEXTO, dtype=np.float32)

    def probabilidade(self, bloco: np.ndarray) -> float:
        """Probabilidade (0 a 1) de haver fala num bloco de 512 samples a 16 kHz."""
        bloco = np.asarray(bloco, dtype=np.float32).reshape(-1)
        if bloco.shape[0] != TAMANHO_BLOCO:
            raise ValueError(f"O bloco precisa ter {TAMANHO_BLOCO} samples.")
        entrada = np.concatenate([self._contexto, bloco])[None, :]
        saida, self._h, self._c = self._sessao.run(
            None, {"input": entrada, "h": self._h, "c": self._c}
        )
        self._contexto = bloco[-_CONTEXTO:]
        return float(np.asarray(saida).reshape(-1)[0])


class EventoFala(StrEnum):
    CONTINUAR = "continuar"
    INICIO = "inicio"  # a fala começou
    FIM = "fim"  # a fala terminou (silêncio depois dela)
    SEM_FALA = "sem_fala"  # ninguém falou dentro do tempo de espera
    LIMITE = "limite"  # a frase passou do tamanho máximo


@dataclass
class DetectorFala:
    """Máquina de estados pura que decide quando a frase começou e terminou.

    Recebe a probabilidade de cada bloco e devolve um evento. Fica separada
    do microfone e do modelo para ser testável com números simples.

    Usa histerese: entra em "fala" acima do `limiar`, mas só conta silêncio
    abaixo de `limiar - 0.15`. Isso evita cortar a frase em sílabas fracas.
    """

    limiar: float = 0.5
    silencio_fim_ms: int = 800
    fala_minima_ms: int = 150
    espera_inicio_s: float = 6.0
    max_frase_s: float = 20.0
    ms_por_bloco: float = TAMANHO_BLOCO / TAXA * 1000

    falando: bool = field(default=False, init=False)
    _ms_total: float = field(default=0.0, init=False)
    _ms_fala_seguida: float = field(default=0.0, init=False)
    _ms_silencio: float = field(default=0.0, init=False)
    _ms_desde_inicio: float = field(default=0.0, init=False)

    def processar(self, prob: float) -> EventoFala:
        self._ms_total += self.ms_por_bloco
        if not self.falando:
            if prob >= self.limiar:
                self._ms_fala_seguida += self.ms_por_bloco
                if self._ms_fala_seguida >= self.fala_minima_ms:
                    self.falando = True
                    self._ms_desde_inicio = self._ms_fala_seguida
                    return EventoFala.INICIO
            else:
                self._ms_fala_seguida = 0.0
            if self._ms_total >= self.espera_inicio_s * 1000:
                return EventoFala.SEM_FALA
            return EventoFala.CONTINUAR

        self._ms_desde_inicio += self.ms_por_bloco
        if prob < self.limiar - 0.15:
            self._ms_silencio += self.ms_por_bloco
        else:
            self._ms_silencio = 0.0
        if self._ms_silencio >= self.silencio_fim_ms:
            return EventoFala.FIM
        if self._ms_desde_inicio >= self.max_frase_s * 1000:
            return EventoFala.LIMITE
        return EventoFala.CONTINUAR
