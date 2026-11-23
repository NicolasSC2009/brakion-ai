"""Skills de informação: hora e data (o clima entra na F4).

A formatação é feita aqui, e não pelo LLM, por dois motivos: os atalhos
locais respondem sem LLM nenhum, e o texto já sai fácil de pronunciar.
"""

from __future__ import annotations

from datetime import datetime

from jarvis.skills.base import SkillContext, SkillResult, skill

DIAS_SEMANA = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]
MESES = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]


def _minutos(m: int) -> str:
    return "1 minuto" if m == 1 else f"{m} minutos"


def formatar_hora(agora: datetime) -> str:
    """Ex.: 'São 14 horas e 35 minutos', 'É meio-dia', 'É 1 hora e 5 minutos'."""
    h, m = agora.hour, agora.minute
    if h == 0:
        base, verbo = "meia-noite", "É"
    elif h == 12:
        base, verbo = "meio-dia", "É"
    elif h == 1:
        base, verbo = "1 hora", "É"
    else:
        base, verbo = f"{h} horas", "São"
    if m == 0:
        return f"{verbo} {base}"
    return f"{verbo} {base} e {_minutos(m)}"


def formatar_data(agora: datetime) -> str:
    """Ex.: 'Hoje é segunda-feira, 23 de novembro de 2026'."""
    dia = "1º" if agora.day == 1 else str(agora.day)
    return (
        f"Hoje é {DIAS_SEMANA[agora.weekday()]}, {dia} de {MESES[agora.month - 1]} de {agora.year}"
    )


@skill("hora_atual")
def hora_atual(ctx: SkillContext) -> SkillResult:
    """Informa a hora atual do computador."""
    agora = ctx.agora()
    return SkillResult(True, formatar_hora(agora), {"hora": agora.strftime("%H:%M")})


@skill("data_atual")
def data_atual(ctx: SkillContext) -> SkillResult:
    """Informa a data de hoje e o dia da semana."""
    agora = ctx.agora()
    return SkillResult(True, formatar_data(agora), {"data": agora.strftime("%Y-%m-%d")})
