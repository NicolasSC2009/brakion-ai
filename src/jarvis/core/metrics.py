"""Cronômetro simples para medir a latência de cada etapa de uma resposta."""

from __future__ import annotations

import time


class Cronometro:
    """Marca o tempo decorrido (em ms) desde a criação até cada etapa."""

    def __init__(self) -> None:
        self._inicio = time.perf_counter()
        self.marcas: dict[str, float] = {}

    def marcar(self, etapa: str) -> None:
        # Guarda só a primeira marca de cada etapa (ex.: o primeiro token).
        self.marcas.setdefault(etapa, (time.perf_counter() - self._inicio) * 1000)

    def resumo(self) -> str:
        return " | ".join(f"{etapa}={ms:.0f}ms" for etapa, ms in self.marcas.items())
