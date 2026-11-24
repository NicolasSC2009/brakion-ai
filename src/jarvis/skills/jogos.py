"""Skill que inicia os mini-jogos por voz (a partida em si roda em jogos/sessao.py)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from jarvis.skills.base import SkillContext, SkillResult, skill

NomeJogo = Literal[
    "adivinhacao", "adivinhacao_inversa", "quiz", "forca", "velha", "pedra_papel_tesoura"
]


@skill("iniciar_jogo")
def iniciar_jogo(
    ctx: SkillContext,
    jogo: Annotated[
        NomeJogo,
        Field(
            description="adivinhacao: o assistente pensa num número e o usuário chuta; "
            "adivinhacao_inversa: o usuário pensa e o assistente chuta; quiz; forca; "
            "velha (jogo da velha); pedra_papel_tesoura."
        ),
    ],
    melhor_de: Annotated[
        int, Field(description="Só para pedra_papel_tesoura: melhor de 3, 5, 7...", ge=1, le=15)
    ] = 3,
    dificuldade: Annotated[
        Literal["facil", "normal", "dificil"], Field(description="Só para o jogo da velha.")
    ] = "normal",
) -> SkillResult:
    """Começa um mini-jogo por voz com o usuário."""
    if ctx.jogos is None:
        return SkillResult(False, "Os jogos não estão disponíveis agora.")
    if jogo == "pedra_papel_tesoura" and melhor_de % 2 == 0:
        melhor_de += 1
    abertura = ctx.jogos.iniciar(jogo, melhor_de=melhor_de, dificuldade=dificuldade)
    # A abertura é falada exatamente como está (o jogo já explica as regras).
    return SkillResult(True, abertura, {"jogo": jogo, "falar_literal": True})
