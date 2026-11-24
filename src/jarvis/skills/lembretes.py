"""Lembretes e timers, guardados no SQLite (sobrevivem a reinícios).

O LLM transforma "daqui a 10 minutos" ou "amanhã às 9" nos parâmetros
`daqui_minutos` ou `horario` + `data`; o cálculo da data final é feito
aqui, em código, para não depender de o LLM fazer conta de calendário.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Annotated

from pydantic import Field

from jarvis.skills.base import SkillContext, SkillResult, skill
from jarvis.skills.info import DIAS_SEMANA


def calcular_quando(
    agora: datetime,
    daqui_minutos: float | None,
    horario: str | None,
    data: str | None,
) -> datetime:
    """Data/hora do lembrete. Levanta ValueError com uma mensagem falável."""
    if daqui_minutos is not None:
        if daqui_minutos <= 0:
            raise ValueError("O tempo precisa ser maior que zero.")
        return agora + timedelta(minutes=daqui_minutos)
    if horario is None:
        raise ValueError("Preciso saber quando: daqui a quanto tempo ou em que horário.")
    try:
        hora = time.fromisoformat(horario)
    except ValueError as erro:
        raise ValueError("Não entendi o horário.") from erro
    if data is not None:
        try:
            dia = date.fromisoformat(data)
        except ValueError as erro:
            raise ValueError("Não entendi a data.") from erro
        quando = datetime.combine(dia, hora)
        if quando <= agora:
            raise ValueError("Esse horário já passou.")
        return quando
    quando = datetime.combine(agora.date(), hora)
    # Só o horário e ele já passou hoje: entende como amanhã.
    return quando if quando > agora else quando + timedelta(days=1)


def descrever_quando(quando: datetime, agora: datetime) -> str:
    """'às 14h30', 'amanhã às 9h', 'na sexta-feira às 8h'."""
    hora = f"{quando.hour}h{quando.minute:02d}" if quando.minute else f"{quando.hour}h"
    dias = (quando.date() - agora.date()).days
    if dias == 0:
        return f"hoje às {hora}"
    if dias == 1:
        return f"amanhã às {hora}"
    if dias < 7:
        dia = DIAS_SEMANA[quando.weekday()]
        artigo = "no" if dia in ("sábado", "domingo") else "na"
        return f"{artigo} {dia} às {hora}"
    return f"em {quando.day}/{quando.month} às {hora}"


def descrever_duracao(minutos: float) -> str:
    total = round(minutos * 60)
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    partes = []
    if h:
        partes.append(f"{h} hora" + ("s" if h > 1 else ""))
    if m:
        partes.append(f"{m} minuto" + ("s" if m > 1 else ""))
    if s:
        partes.append(f"{s} segundo" + ("s" if s > 1 else ""))
    return " e ".join(partes) or "0 segundos"


def _indisponivel(ctx: SkillContext) -> SkillResult | None:
    if ctx.banco is None:
        return SkillResult(False, "Os lembretes não estão disponíveis agora.")
    return None


def _avisar(ctx: SkillContext) -> None:
    if ctx.agendador is not None:
        ctx.agendador.avisar_mudanca()


@skill("criar_lembrete")
def criar_lembrete(
    ctx: SkillContext,
    texto: Annotated[str, Field(description="Do que lembrar.", min_length=1, max_length=200)],
    daqui_minutos: Annotated[
        float | None,
        Field(
            description="Para tempos relativos: daqui a quantos minutos.", gt=0, le=60 * 24 * 365
        ),
    ] = None,
    horario: Annotated[
        str | None, Field(description="Para horários: HH:MM (24 h).", pattern=r"^\d{1,2}:\d{2}$")
    ] = None,
    data: Annotated[
        str | None,
        Field(description="Data AAAA-MM-DD, se não for hoje.", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    ] = None,
) -> SkillResult:
    """Cria um lembrete para daqui a X minutos ou para um horário (e data) específico."""
    if (erro := _indisponivel(ctx)) is not None:
        return erro
    agora = ctx.agora()
    try:
        quando = calcular_quando(agora, daqui_minutos, horario, data)
    except ValueError as erro:
        return SkillResult(False, str(erro))
    id_ = ctx.banco.criar_lembrete(texto, quando, "lembrete")
    _avisar(ctx)
    return SkillResult(
        True,
        f"Vou lembrar {descrever_quando(quando, agora)}: {texto}",
        {"id": id_, "quando": quando.isoformat(timespec="minutes")},
    )


@skill("criar_timer")
def criar_timer(
    ctx: SkillContext,
    minutos: Annotated[
        float, Field(description="Duração em minutos (pode ser fração).", gt=0, le=24 * 60)
    ],
) -> SkillResult:
    """Inicia um timer sem assunto. Só quando o usuário disser 'timer' ou 'cronômetro'."""
    if (erro := _indisponivel(ctx)) is not None:
        return erro
    duracao = descrever_duracao(minutos)
    quando = ctx.agora() + timedelta(minutes=minutos)
    id_ = ctx.banco.criar_lembrete(f"timer de {duracao}", quando, "timer")
    _avisar(ctx)
    return SkillResult(True, f"Timer de {duracao} iniciado", {"id": id_})


@skill("listar_lembretes")
def listar_lembretes(ctx: SkillContext) -> SkillResult:
    """Lista os lembretes e timers pendentes (com o número de cada um)."""
    if (erro := _indisponivel(ctx)) is not None:
        return erro
    agora = ctx.agora()
    pendentes = ctx.banco.pendentes()
    if not pendentes:
        return SkillResult(True, "Não há lembretes pendentes")
    itens = [f"número {p.id}, {p.texto}, {descrever_quando(p.quando, agora)}" for p in pendentes]
    return SkillResult(
        True,
        f"{len(pendentes)} pendente(s): " + "; ".join(itens),
        {"lembretes": [{"id": p.id, "texto": p.texto} for p in pendentes]},
    )


@skill("cancelar_lembrete")
def cancelar_lembrete(
    ctx: SkillContext,
    id: Annotated[int, Field(description="Número do lembrete (veja listar_lembretes).", ge=1)],
) -> SkillResult:
    """Cancela um lembrete ou timer pelo número."""
    if (erro := _indisponivel(ctx)) is not None:
        return erro
    lembrete = ctx.banco.obter_lembrete(id)
    if lembrete is None or lembrete.status != "pendente":
        return SkillResult(False, f"Não há lembrete pendente com o número {id}.")
    ctx.banco.marcar_lembrete(id, "cancelado")
    _avisar(ctx)
    return SkillResult(True, f"Cancelado: {lembrete.texto}")
