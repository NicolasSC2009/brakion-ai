"""Efeito de voz próprio do Jarvis: o timbre de "IA mordomo".

A ideia é soar sintético e elegante sem imitar nenhuma voz existente:

1. brilho: realce suave de agudos (acima de ~3 kHz), dá presença e clareza;
2. chorus: uma cópia da voz com atraso de poucos milissegundos que oscila
   devagar; é isso que dá o caráter "eletrônico";
3. reverb: reflexão curta, como uma sala pequena e seca;
4. limitador suave para nada estourar.

Tudo em numpy/scipy, determinístico (mesma entrada → mesma saída), sem
estado entre chamadas, então dá para aplicar frase por frase.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy import signal

from jarvis.config import EfeitoCfg


def aplicar_efeito(audio: np.ndarray, taxa: int, cfg: EfeitoCfg) -> np.ndarray:
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    if not cfg.ativo or x.size == 0:
        return x
    pico_original = float(np.max(np.abs(x))) or 1.0

    if cfg.brilho_db > 0:
        agudos = signal.sosfilt(_passa_altas(taxa), x).astype(np.float32)
        ganho = 10 ** (cfg.brilho_db / 20) - 1
        x = x + ganho * agudos

    if cfg.chorus > 0:
        x = (1 - cfg.chorus / 2) * x + cfg.chorus * _atraso_modulado(x, taxa)

    if cfg.reverb > 0:
        cauda = signal.fftconvolve(x, _resposta_sala(taxa))[: x.size + taxa // 4]
        seco = np.pad(x, (0, cauda.size - x.size))
        x = (seco + cfg.reverb * cauda).astype(np.float32)

    # Volta ao volume original e limita com tanh (satura suave em vez de cortar).
    pico = float(np.max(np.abs(x))) or 1.0
    x = x * (min(pico_original, 0.9) / pico)
    return np.tanh(x * 1.2).astype(np.float32) / np.float32(np.tanh(1.2))


@lru_cache(maxsize=4)
def _passa_altas(taxa: int) -> np.ndarray:
    return signal.butter(2, 3000, btype="highpass", fs=taxa, output="sos")


def _atraso_modulado(x: np.ndarray, taxa: int) -> np.ndarray:
    """Cópia atrasada entre 4 e 7 ms, com o atraso oscilando a 0,3 Hz."""
    n = np.arange(x.size, dtype=np.float32)
    atraso = (5.5 + 1.5 * np.sin(2 * np.pi * 0.3 * n / taxa)) * taxa / 1000
    return np.interp(n - atraso, n, x, left=0.0).astype(np.float32)


@lru_cache(maxsize=4)
def _resposta_sala(taxa: int) -> np.ndarray:
    """Resposta ao impulso sintética: ruído que decai em ~0,25 s (semente fixa)."""
    tamanho = int(taxa * 0.25)
    gerador = np.random.default_rng(42)
    t = np.arange(tamanho) / taxa
    ir = gerador.standard_normal(tamanho) * np.exp(-t / 0.06)
    ir[: int(taxa * 0.008)] = 0  # pré-atraso de 8 ms
    return (ir / np.sqrt(np.sum(ir**2))).astype(np.float32)


def gerar_bipe(taxa: int, freq: float = 880.0, duracao_s: float = 0.08) -> np.ndarray:
    """Bipe curto e suave (com fade) para avisar que começou a ouvir."""
    t = np.arange(int(taxa * duracao_s)) / taxa
    envelope = np.minimum(1, np.minimum(t, t[::-1]) / 0.01)
    return (0.25 * np.sin(2 * np.pi * freq * t) * envelope).astype(np.float32)
