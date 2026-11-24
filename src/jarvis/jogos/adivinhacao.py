"""Adivinhação de número, nos dois sentidos.

- `JarvisPensa`: o Jarvis sorteia, você chuta e ele diz "maior" ou "menor".
- `UsuarioPensa`: você pensa, ele chuta por busca binária (no máximo 7
  palpites de 1 a 100) e percebe se as suas respostas se contradizem.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import StrEnum


class Dica(StrEnum):
    MAIOR = "maior"
    MENOR = "menor"
    ACERTOU = "acertou"


@dataclass
class JarvisPensa:
    minimo: int = 1
    maximo: int = 100
    rng: random.Random = field(default_factory=random.Random)
    tentativas: int = field(default=0, init=False)
    terminou: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.segredo = self.rng.randint(self.minimo, self.maximo)

    def chutar(self, numero: int) -> Dica:
        if self.terminou:
            raise RuntimeError("O jogo já terminou.")
        if not self.minimo <= numero <= self.maximo:
            raise ValueError(f"O número precisa estar entre {self.minimo} e {self.maximo}.")
        self.tentativas += 1
        if numero == self.segredo:
            self.terminou = True
            return Dica.ACERTOU
        return Dica.MAIOR if self.segredo > numero else Dica.MENOR


class Contradicao(Exception):
    """As respostas do usuário não deixam nenhum número possível."""


@dataclass
class UsuarioPensa:
    minimo: int = 1
    maximo: int = 100
    tentativas: int = field(default=0, init=False)
    terminou: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self._baixo, self._alto = self.minimo, self.maximo
        self.palpite = self._calcular()

    def _calcular(self) -> int:
        if self._baixo > self._alto:
            raise Contradicao
        return (self._baixo + self._alto) // 2

    def responder(self, dica: Dica) -> int | None:
        """Recebe a dica sobre o palpite atual; devolve o próximo palpite (None = acertou)."""
        self.tentativas += 1
        if dica is Dica.ACERTOU:
            self.terminou = True
            return None
        if dica is Dica.MAIOR:
            self._baixo = self.palpite + 1
        else:
            self._alto = self.palpite - 1
        self.palpite = self._calcular()
        return self.palpite
