"""Jogo da velha com IA por minimax.

Posições como num teclado de telefone:

    1 | 2 | 3
    4 | 5 | 6
    7 | 8 | 9

Você é X e começa; o Jarvis é O. No nível "difícil" ele é perfeito (o
melhor que dá é empatar); no "normal" ele erra de propósito às vezes.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from functools import cache

LINHAS = (
    (0, 1, 2),
    (3, 4, 5),
    (6, 7, 8),
    (0, 3, 6),
    (1, 4, 7),
    (2, 5, 8),
    (0, 4, 8),
    (2, 4, 6),
)
NOMES_POSICOES = {
    1: "o canto superior esquerdo",
    2: "o meio de cima",
    3: "o canto superior direito",
    4: "o meio da esquerda",
    5: "o centro",
    6: "o meio da direita",
    7: "o canto inferior esquerdo",
    8: "o meio de baixo",
    9: "o canto inferior direito",
}
# Frases faladas → posição (texto já normalizado, sem acento).
_FRASES_POSICAO = [
    (
        (
            "canto superior esquerdo",
            "canto de cima esquerdo",
            "canto de cima da esquerda",
            "superior esquerdo",
        ),
        1,
    ),
    (
        (
            "canto superior direito",
            "canto de cima direito",
            "canto de cima da direita",
            "superior direito",
        ),
        3,
    ),
    (
        (
            "canto inferior esquerdo",
            "canto de baixo esquerdo",
            "canto de baixo da esquerda",
            "inferior esquerdo",
        ),
        7,
    ),
    (
        (
            "canto inferior direito",
            "canto de baixo direito",
            "canto de baixo da direita",
            "inferior direito",
        ),
        9,
    ),
    (("meio de cima", "centro de cima", "meio superior", "superior do meio", "em cima no meio"), 2),
    (
        (
            "meio de baixo",
            "centro de baixo",
            "meio inferior",
            "inferior do meio",
            "embaixo no meio",
        ),
        8,
    ),
    (("meio da esquerda", "centro da esquerda", "meio esquerdo", "esquerda no meio"), 4),
    (("meio da direita", "centro da direita", "meio direito", "direita no meio"), 6),
    (("centro", "meio"), 5),
]


def vencedor(casas: tuple[str, ...]) -> str | None:
    """'X', 'O', 'empate' ou None (o jogo continua)."""
    for a, b, c in LINHAS:
        if casas[a] != " " and casas[a] == casas[b] == casas[c]:
            return casas[a]
    return "empate" if " " not in casas else None


@cache
def _minimax(casas: tuple[str, ...], vez: str) -> int:
    """Valor da posição para O: +1 ganha, 0 empata, -1 perde (com jogo perfeito)."""
    fim = vencedor(casas)
    if fim == "O":
        return 1
    if fim == "X":
        return -1
    if fim == "empate":
        return 0
    proximo = "X" if vez == "O" else "O"
    valores = [
        _minimax((*casas[:i], vez, *casas[i + 1 :]), proximo) for i in range(9) if casas[i] == " "
    ]
    return max(valores) if vez == "O" else min(valores)


def melhor_jogada(casas: tuple[str, ...]) -> int:
    """Índice (0-8) da melhor jogada para O. Em empate de valor, prefere centro e cantos."""
    preferencia = [4, 0, 2, 6, 8, 1, 3, 5, 7]
    livres = [i for i in preferencia if casas[i] == " "]
    return max(livres, key=lambda i: _minimax((*casas[:i], "O", *casas[i + 1 :]), "X"))


def interpretar_posicao(texto_normalizado: str) -> int | None:
    """'canto superior esquerdo' → 1, 'o centro' → 5, 'nove' → 9."""
    from jarvis.jogos.texto import extrair_numero

    for frases, posicao in _FRASES_POSICAO:
        if any(f in texto_normalizado for f in frases):
            return posicao
    numero = extrair_numero(texto_normalizado)
    return numero if numero is not None and 1 <= numero <= 9 else None


@dataclass
class JogoDaVelha:
    dificuldade: str = "normal"  # "facil", "normal" ou "dificil"
    rng: random.Random = field(default_factory=random.Random)
    casas: list[str] = field(default_factory=lambda: [" "] * 9)

    @property
    def resultado(self) -> str | None:
        return vencedor(tuple(self.casas))

    def livres(self) -> list[int]:
        return [i + 1 for i, c in enumerate(self.casas) if c == " "]

    def jogar_usuario(self, posicao: int) -> None:
        if self.resultado is not None:
            raise RuntimeError("O jogo já terminou.")
        if not 1 <= posicao <= 9:
            raise ValueError("A posição vai de 1 a 9.")
        if self.casas[posicao - 1] != " ":
            raise ValueError(f"A posição {posicao} já está ocupada.")
        self.casas[posicao - 1] = "X"

    def jogar_jarvis(self) -> int:
        """Faz a jogada do Jarvis e devolve a posição (1-9)."""
        if self.resultado is not None:
            raise RuntimeError("O jogo já terminou.")
        chance_de_errar = {"facil": 0.6, "normal": 0.25, "dificil": 0.0}.get(self.dificuldade, 0.25)
        livres = [p - 1 for p in self.livres()]
        if self.rng.random() < chance_de_errar:
            indice = self.rng.choice(livres)
        else:
            indice = melhor_jogada(tuple(self.casas))
        self.casas[indice] = "O"
        return indice + 1

    def descrever(self) -> str:
        """Tabuleiro em frase falável."""

        def lista(marca: str) -> str:
            posicoes = [str(i + 1) for i, c in enumerate(self.casas) if c == marca]
            return ", ".join(posicoes) or "nenhuma"

        return (
            f"Você tem X em {lista('X')}. Eu tenho O em {lista('O')}. "
            f"Livres: {', '.join(map(str, self.livres())) or 'nenhuma'}"
        )

    def desenho(self) -> str:
        """Tabuleiro em texto (para o terminal e, na F7, para o HUD)."""
        c = [m if m != " " else str(i + 1) for i, m in enumerate(self.casas)]
        linhas = [f" {c[i]} | {c[i + 1]} | {c[i + 2]}" for i in (0, 3, 6)]
        return "\n-----------\n".join(linhas)
