"""Serviços compartilhados pelos modos texto e voz: banco, índice de apps e agendador."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from jarvis.config import RAIZ_PROJETO, Config
from jarvis.core.db import Banco, Lembrete
from jarvis.core.scheduler import Agendador
from jarvis.skills.apps import IndiceApps


@dataclass
class Servicos:
    banco: Banco
    apps: IndiceApps
    agendador: Agendador

    def para_skills(self, controle: Any = None) -> dict[str, Any]:
        return {
            "banco": self.banco,
            "apps": self.apps,
            "agendador": self.agendador,
            "controle": controle,
        }


def criar_servicos(
    cfg: Config, ao_disparar: Callable[[Lembrete, bool], Awaitable[None]] | None = None
) -> Servicos:
    banco = Banco(RAIZ_PROJETO / cfg.memoria.banco)
    apps = IndiceApps(RAIZ_PROJETO / "data" / "apps_cache.json")
    # O Get-StartApps leva ~1 s: carrega em segundo plano para não atrasar a abertura.
    apps.carregar_em_segundo_plano()
    return Servicos(banco, apps, Agendador(banco, ao_disparar))


def frase_do_lembrete(lembrete: Lembrete, atrasado: bool, tratamento: str) -> str:
    if lembrete.tipo == "timer":
        return f"{tratamento.capitalize()}, o {lembrete.texto} terminou."
    if atrasado:
        return (
            f"{tratamento.capitalize()}, um lembrete das {lembrete.quando:%H:%M} "
            f"ficou para trás enquanto eu estava desligado: {lembrete.texto}."
        )
    return f"{tratamento.capitalize()}, você me pediu para lembrar: {lembrete.texto}."
