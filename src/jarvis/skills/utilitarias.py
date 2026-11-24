"""Utilitárias: o que o Jarvis sabe fazer e modo não perturbe.

("pare", "cancela" e "repete" são tratados antes do LLM, em core/intents.py,
porque precisam ser instantâneos e previsíveis.)
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from jarvis.skills.base import SkillContext, SkillResult, skill

# Módulo da skill → como descrever o grupo em voz alta.
_GRUPOS = {
    "apps": "abrir e fechar programas",
    "web": "abrir sites e pesquisar na internet",
    "media": "controlar o volume e a música",
    "info": "dizer a hora e a data",
    "clima": "dar a previsão do tempo",
    "noticias": "contar as notícias do momento",
    "lembretes": "criar lembretes e timers",
    "memoria": "guardar o que você me pedir para lembrar",
    "ditado": "digitar o que você ditar",
    "tela": "capturar e descrever a tela",
    "sistema": "bloquear, suspender, reiniciar ou desligar o computador",
    "jogos": "jogar adivinhação, quiz, forca, jogo da velha e pedra, papel e tesoura",
    "agente_jogos": "jogar sozinho o Dino do Chrome",
}


def resumo_habilidades(modulos: list[str]) -> str:
    grupos = [_GRUPOS[m] for m in _GRUPOS if m in modulos]
    if not grupos:
        return "Por enquanto, só conversar"
    if len(grupos) == 1:
        return f"Posso {grupos[0]}"
    return "Posso " + ", ".join(grupos[:-1]) + " e " + grupos[-1]


@skill("listar_habilidades")
def listar_habilidades() -> SkillResult:
    """Diz em uma frase o que o assistente sabe fazer."""
    from jarvis.skills.registry import REGISTRO

    modulos = sorted({s.func.__module__.rsplit(".", 1)[-1] for s in REGISTRO.listar()})
    return SkillResult(True, resumo_habilidades(modulos))


@skill("nao_perturbe")
def nao_perturbe(
    ctx: SkillContext,
    ativar: Annotated[bool, Field(description="true liga o não perturbe; false desliga.")],
) -> SkillResult:
    """Liga ou desliga o modo não perturbe (sem falas por conta própria e sem wake word)."""
    if ctx.controle is None:
        return SkillResult(False, "O modo não perturbe não está disponível agora.")
    ctx.controle.definir_nao_perturbe(ativar)
    if ativar:
        return SkillResult(
            True, "Não perturbe ligado. Lembretes viram só notificação; use o atalho para me chamar"
        )
    return SkillResult(True, "Não perturbe desligado")
