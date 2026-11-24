"""Pedra, papel e tesoura, em melhor de N."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from jarvis.jogos.forca import sem_acento

OPCOES = ("pedra", "papel", "tesoura")
_VENCE = {"pedra": "tesoura", "papel": "pedra", "tesoura": "papel"}


def interpretar_jogada(texto: str) -> str | None:
    base = sem_acento(texto)
    achadas = [o for o in OPCOES if o in base]
    if len(achadas) == 1:
        return achadas[0]
    if achadas:
        return None  # "pedra ou papel": ambíguo
    # Palavra solta mal reconhecida ("Pedro" no lugar de "pedra").
    from rapidfuzz import fuzz, process

    palavras = base.replace(".", " ").replace("!", " ").split()
    if len(palavras) != 1:
        return None
    melhor = process.extractOne(palavras[0], OPCOES, scorer=fuzz.ratio, score_cutoff=75)
    return melhor[0] if melhor else None


def resultado(sua: str, minha: str) -> str:
    """'voce', 'jarvis' ou 'empate'."""
    if sua == minha:
        return "empate"
    return "voce" if _VENCE[sua] == minha else "jarvis"


@dataclass
class PedraPapelTesoura:
    melhor_de: int = 3
    rng: random.Random = field(default_factory=random.Random)
    pontos_voce: int = field(default=0, init=False)
    pontos_jarvis: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if self.melhor_de < 1 or self.melhor_de % 2 == 0:
            raise ValueError("Use melhor de um número ímpar (3, 5, 7...).")

    @property
    def para_vencer(self) -> int:
        return self.melhor_de // 2 + 1

    @property
    def terminou(self) -> bool:
        return max(self.pontos_voce, self.pontos_jarvis) >= self.para_vencer

    def jogar(self, sua: str) -> tuple[str, str]:
        """Devolve (jogada do Jarvis, resultado da rodada)."""
        if self.terminou:
            raise RuntimeError("A partida já terminou.")
        minha = self.rng.choice(OPCOES)
        quem = resultado(sua, minha)
        if quem == "voce":
            self.pontos_voce += 1
        elif quem == "jarvis":
            self.pontos_jarvis += 1
        return minha, quem
