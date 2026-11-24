"""Memória persistente: fatos que você pede para o Jarvis lembrar.

Os fatos vão para o system prompt em toda conversa, então o LLM "sabe"
deles sem precisar consultar. Apagar pede confirmação.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from jarvis.skills.base import Risco, SkillContext, SkillResult, skill


@skill("lembrar_fato")
def lembrar_fato(
    ctx: SkillContext,
    fato: Annotated[
        str,
        Field(
            description="O fato, em terceira pessoa (ex.: 'O time do usuário é o Criciúma').",
            min_length=3,
            max_length=300,
        ),
    ],
) -> SkillResult:
    """Guarda um fato sobre o usuário para lembrar em conversas futuras."""
    if ctx.banco is None:
        return SkillResult(False, "A memória não está disponível agora.")
    limite = ctx.config.memoria.max_fatos
    if limite and len(ctx.banco.listar_fatos(limite=limite + 1)) >= limite:
        return SkillResult(
            False, f"A memória está cheia ({limite} fatos). Peça para esquecer algum."
        )
    ctx.banco.adicionar_fato(fato)
    return SkillResult(True, "Anotado")


@skill(
    "esquecer_fato",
    risco=Risco.MEDIO,
    requer_confirmacao=True,
    pergunta_confirmacao="Apagar da memória o que fala sobre '{trecho}'?",
)
def esquecer_fato(
    ctx: SkillContext,
    trecho: Annotated[
        str,
        Field(description="Palavra ou trecho do fato a esquecer.", min_length=2, max_length=100),
    ],
) -> SkillResult:
    """Apaga da memória os fatos que contêm o trecho informado."""
    if ctx.banco is None:
        return SkillResult(False, "A memória não está disponível agora.")
    encontrados = ctx.banco.buscar_fatos(trecho)
    if not encontrados:
        return SkillResult(False, f"Não encontrei nada sobre '{trecho}' na memória.")
    apagados = ctx.banco.remover_fatos([f.id for f in encontrados])
    return SkillResult(True, f"{apagados} lembrança(s) apagada(s)")


@skill("listar_fatos")
def listar_fatos(ctx: SkillContext) -> SkillResult:
    """Diz quais fatos sobre o usuário estão guardados na memória."""
    if ctx.banco is None:
        return SkillResult(False, "A memória não está disponível agora.")
    fatos = ctx.banco.listar_fatos(limite=ctx.config.memoria.max_fatos)
    if not fatos:
        return SkillResult(True, "Ainda não guardei nenhum fato")
    return SkillResult(True, "; ".join(f.texto for f in fatos), {"total": len(fatos)})
