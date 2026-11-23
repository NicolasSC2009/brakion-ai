"""Divide o texto que chega do LLM em frases completas.

Na F2 o TTS vai falar cada frase assim que ela terminar de chegar, sem
esperar a resposta inteira. É isso que permite a primeira palavra sair em
menos de 2 s mesmo com respostas longas.
"""

from __future__ import annotations

import re

# Fim de frase = pontuação seguida de espaço. Exigir o espaço evita cortar
# números como "3.5" ou horários como "14:30".
_FIM_DE_FRASE = re.compile(r"(?<=[.!?…;:])\s+")


class DivisorFrases:
    def __init__(self, min_caracteres: int = 12) -> None:
        # Frases muito curtas ("Pronto.") são juntadas com a próxima para o
        # TTS não soar picotado.
        self.min_caracteres = min_caracteres
        self._buffer = ""

    def alimentar(self, texto: str) -> list[str]:
        self._buffer += texto
        partes = _FIM_DE_FRASE.split(self._buffer)
        # O último pedaço ainda pode estar incompleto.
        self._buffer = partes.pop()
        frases: list[str] = []
        pendente = ""
        for parte in partes:
            pendente = f"{pendente} {parte}".strip() if pendente else parte.strip()
            if len(pendente) >= self.min_caracteres:
                frases.append(pendente)
                pendente = ""
        if pendente:
            self._buffer = f"{pendente} {self._buffer}" if self._buffer else pendente + " "
        return frases

    def finalizar(self) -> list[str]:
        resto = self._buffer.strip()
        self._buffer = ""
        return [resto] if resto else []
