"""Forca falada.

As letras podem ser ditas pelo nome ("bê", "agá", "jota"), e a comparação
ignora acentos: dizer "a" revela "á", "ã" e "â"; "c" revela "ç".
Também dá para chutar a palavra inteira.
"""

from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass, field

PALAVRAS = [
    "abacaxi",
    "abelha",
    "bicicleta",
    "biblioteca",
    "borboleta",
    "brigadeiro",
    "cachoeira",
    "caderno",
    "camelo",
    "castelo",
    "chocolate",
    "computador",
    "dinossauro",
    "elefante",
    "escada",
    "estrela",
    "floresta",
    "foguete",
    "girafa",
    "girassol",
    "guitarra",
    "janela",
    "lanterna",
    "laranja",
    "limonada",
    "mochila",
    "montanha",
    "morango",
    "pinguim",
    "pipoca",
    "planeta",
    "relógio",
    "sorvete",
    "tartaruga",
    "teclado",
    "telefone",
    "tesoura",
    "travesseiro",
    "violino",
    "vulcão",
    "abóbora",
    "pássaro",
    "maçã",
    "coração",
    "avião",
    "jacaré",
    "farol",
    "pão de queijo",
    "chimarrão",
]

# Como as letras são faladas → letra.
NOMES_LETRAS = {
    "a": "a",
    "be": "b",
    "bê": "b",
    "ce": "c",
    "cê": "c",
    "de": "d",
    "dê": "d",
    "e": "e",
    "efe": "f",
    "ge": "g",
    "gê": "g",
    "aga": "h",
    "agá": "h",
    "i": "i",
    "jota": "j",
    "ka": "k",
    "ca": "k",
    "ele": "l",
    "eme": "m",
    "ene": "n",
    "o": "o",
    "pe": "p",
    "pê": "p",
    "que": "q",
    "quê": "q",
    "erre": "r",
    "esse": "s",
    "te": "t",
    "tê": "t",
    "u": "u",
    "ve": "v",
    "vê": "v",
    "dablio": "w",
    "dáblio": "w",
    "xis": "x",
    "ipsilon": "y",
    "ípsilon": "y",
    "ze": "z",
    "zê": "z",
    "cedilha": "c",
}
ERROS_MAXIMOS = 6


def sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def interpretar_letra(texto: str) -> str | None:
    """'letra bê' → 'b', 'é o agá' → 'h', 'z' → 'z'. None se não for uma letra só."""
    base = re.sub(r"[^\w\s]", " ", sem_acento(texto))
    depois_de_letra = re.search(r"\bletra\s+(\w+)", base)
    if depois_de_letra:
        palavra = depois_de_letra.group(1)
    else:
        palavras = base.split()
        ignoradas = {"a", "o", "e", "com", "tem", "eu", "chuto", "digo", "acho", "que", "vou"}
        candidatas = [p for p in palavras if p not in ignoradas] or palavras
        if len(candidatas) != 1:
            return None
        palavra = candidatas[0]
    if len(palavra) == 1 and palavra.isalpha():
        return palavra
    return NOMES_LETRAS.get(palavra)


@dataclass
class Forca:
    palavra: str = ""
    rng: random.Random = field(default_factory=random.Random)
    tentadas: set[str] = field(default_factory=set, init=False)
    erros: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if not self.palavra:
            self.palavra = self.rng.choice(PALAVRAS)
        self._base = sem_acento(self.palavra)

    @property
    def letras_da_palavra(self) -> set[str]:
        return {c for c in self._base if c.isalpha()}

    @property
    def ganhou(self) -> bool:
        return self.letras_da_palavra <= self.tentadas

    @property
    def perdeu(self) -> bool:
        return self.erros >= ERROS_MAXIMOS

    @property
    def terminou(self) -> bool:
        return self.ganhou or self.perdeu

    @property
    def restantes(self) -> int:
        return ERROS_MAXIMOS - self.erros

    def chutar_letra(self, letra: str) -> bool | None:
        """True = acertou, False = errou, None = letra já tentada."""
        letra = sem_acento(letra)[:1]
        if letra in self.tentadas:
            return None
        self.tentadas.add(letra)
        if letra in self.letras_da_palavra:
            return True
        self.erros += 1
        return False

    def chutar_palavra(self, chute: str) -> bool:
        if sem_acento(chute).replace(" ", "") == self._base.replace(" ", ""):
            self.tentadas |= self.letras_da_palavra
            return True
        self.erros += 2  # chute errado da palavra custa caro
        return False

    def mascara(self) -> str:
        """'_ _ a _ _' (para tela)."""
        return " ".join(
            orig if (not base.isalpha() or base in self.tentadas) else "_"
            for orig, base in zip(self.palavra, self._base, strict=True)
        )

    def falavel(self) -> str:
        """'branco, a, branco' (para voz). Espaços viram 'espaço'."""
        partes = []
        for orig, base in zip(self.palavra, self._base, strict=True):
            if orig == " ":
                partes.append("espaço")
            elif base in self.tentadas:
                partes.append(orig)
            else:
                partes.append("branco")
        return ", ".join(partes)
