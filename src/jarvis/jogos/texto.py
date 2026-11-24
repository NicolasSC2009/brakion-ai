"""Interpretação de respostas faladas: números por extenso, sim/não etc."""

from __future__ import annotations

import re

from jarvis.core.intents import normalizar_comando

_UNIDADES = {
    "zero": 0,
    "um": 1,
    "uma": 1,
    "dois": 2,
    "duas": 2,
    "tres": 3,
    "quatro": 4,
    "cinco": 5,
    "seis": 6,
    "sete": 7,
    "oito": 8,
    "nove": 9,
    "dez": 10,
    "onze": 11,
    "doze": 12,
    "treze": 13,
    "catorze": 14,
    "quatorze": 14,
    "quinze": 15,
    "dezesseis": 16,
    "dezessete": 17,
    "dezoito": 18,
    "dezenove": 19,
}
_DEZENAS = {
    "vinte": 20,
    "trinta": 30,
    "quarenta": 40,
    "cinquenta": 50,
    "sessenta": 60,
    "setenta": 70,
    "oitenta": 80,
    "noventa": 90,
}


def normalizar(texto: str) -> str:
    return normalizar_comando(texto)


def extrair_numero(texto: str) -> int | None:
    """Primeiro número da frase, em dígitos ("42") ou por extenso ("quarenta e dois").

    Vai até 100, que é o que os jogos precisam.
    """
    comando = normalizar(texto)
    digitos = re.search(r"\d+", comando)
    if digitos:
        return int(digitos.group())
    palavras = comando.split()
    for i, palavra in enumerate(palavras):
        if palavra in ("cem", "cento"):
            return 100
        if palavra in _DEZENAS:
            valor = _DEZENAS[palavra]
            if i + 2 < len(palavras) and palavras[i + 1] == "e" and palavras[i + 2] in _UNIDADES:
                unidade = _UNIDADES[palavras[i + 2]]
                if unidade < 10:
                    valor += unidade
            return valor
        if palavra in _UNIDADES:
            return _UNIDADES[palavra]
    return None


_SAIR = re.compile(
    r"^(?:sair|sai|sair do jogo|sai do jogo|parar de jogar|para de jogar|chega de jogo"
    r"|encerra(?:r)? o jogo|fim de jogo|terminar o jogo|termina o jogo|desisto|chega"
    r"|nao quero mais jogar)$"
)


def quer_sair(texto: str) -> bool:
    return bool(_SAIR.match(normalizar(texto)))
