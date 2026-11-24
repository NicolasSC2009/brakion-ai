"""Skills do agente que joga sozinho na tela (só jogos offline da allowlist).

NUNCA use em jogos online, multiplayer, competitivos ou com anti-cheat.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from jarvis.agentes.allowlist import JOGOS_PERMITIDOS, JogoNaoPermitido
from jarvis.skills.base import Risco, SkillContext, SkillResult, skill


@skill(
    "jogar_sozinho",
    risco=Risco.MEDIO,
    requer_confirmacao=True,
    pergunta_confirmacao=(
        "Vou assumir o teclado para jogar o {jogo} no Chrome. F12, ou o mouse no canto "
        "superior esquerdo, param na hora. Começo?"
    ),
)
def jogar_sozinho(
    ctx: SkillContext,
    jogo: Annotated[
        str,
        Field(
            description=f"Jogo offline permitido. Opções: {', '.join(JOGOS_PERMITIDOS)}.",
            max_length=40,
        ),
    ],
) -> SkillResult:
    """O assistente joga sozinho um jogo simples e offline na tela (ex.: o Dino do Chrome)."""
    if ctx.agente is None:
        return SkillResult(False, "O agente de jogos não está disponível agora.")
    chave = jogo.strip().lower()
    if chave in ("dinossauro", "dino do chrome", "jogo do dinossauro"):
        chave = "dino"
    try:
        permitido = ctx.agente.iniciar(chave)
    except JogoNaoPermitido:
        return SkillResult(
            False,
            "Só jogo sozinho jogos offline da lista permitida, como o Dino do Chrome. "
            "Jogos online ou competitivos, nunca",
        )
    except RuntimeError as erro:
        return SkillResult(False, str(erro))
    return SkillResult(True, f"Jogando o {permitido.nome}. Aperte F12 para parar")


@skill("parar_jogo_sozinho")
def parar_jogo_sozinho(ctx: SkillContext) -> SkillResult:
    """Para o agente que está jogando sozinho."""
    if ctx.agente is None or not ctx.agente.parar():
        return SkillResult(False, "Não estou jogando nada agora.")
    return SkillResult(True, "Parei de jogar")
