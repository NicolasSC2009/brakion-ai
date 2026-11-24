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


_VIRGULA = re.compile(r",\s+")


class DivisorFrases:
    def __init__(self, min_caracteres: int = 12, min_virgula_inicial: int | None = 25) -> None:
        # Frases muito curtas ("Pronto.") são juntadas com a próxima para o
        # TTS não soar picotado.
        self.min_caracteres = min_caracteres
        # O edge-tts demora mais quanto maior o texto. Por isso a PRIMEIRA frase
        # também é cortada na primeira vírgula depois de N caracteres: o primeiro
        # som sai antes, e o resto é sintetizado enquanto ele toca.
        # None desliga o corte.
        self.min_virgula_inicial = min_virgula_inicial
        self._buffer = ""
        self._emitiu = False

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
        if not frases and not self._emitiu and self.min_virgula_inicial is not None:
            frases = self._cortar_na_virgula()
        self._emitiu = self._emitiu or bool(frases)
        return frases

    def _cortar_na_virgula(self) -> list[str]:
        for virgula in _VIRGULA.finditer(self._buffer):
            if virgula.start() >= self.min_virgula_inicial:
                frase = self._buffer[: virgula.start() + 1].strip()
                self._buffer = self._buffer[virgula.end() :]
                return [frase]
        return []

    def finalizar(self) -> list[str]:
        resto = self._buffer.strip()
        self._buffer = ""
        return [resto] if resto else []
