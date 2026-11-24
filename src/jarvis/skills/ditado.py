"""Digitar e ditar no app em foco.

- `digitar_texto`: digita um texto pronto (ex.: "digita meu e-mail ...").
- `iniciar_ditado`: entra no modo ditado (só no modo voz). Tudo o que você
  falar é digitado na janela em foco até você dizer "fim do ditado".

Digitamos com SendInput em modo Unicode: acentos e "ç" saem certos em
qualquer layout de teclado, e nada passa pela área de transferência.
"""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import Field

from jarvis import winapi
from jarvis.core.intents import normalizar_comando
from jarvis.skills.base import SkillContext, SkillResult, skill

_FIM_DITADO = re.compile(
    r"^(?:fim do ditado|terminar ditado|termina o ditado|parar ditado|para o ditado"
    r"|encerrar ditado|encerra o ditado|sair do ditado)$"
)
# O Whisper pontua sozinho; "nova linha" vira um Enter de verdade.
_NOVA_LINHA = re.compile(
    r"\s*\b(?:nova linha|próxima linha|proxima linha|pula linha|parágrafo|paragrafo)\b[.,!]?\s*",
    re.IGNORECASE,
)


def eh_fim_do_ditado(texto: str) -> bool:
    return bool(_FIM_DITADO.match(normalizar_comando(texto)))


def preparar_ditado(texto: str) -> str:
    """Trata "nova linha" e acrescenta o espaço entre uma frase ditada e a próxima."""
    texto = texto.strip()
    if not texto:
        return ""
    convertido = _NOVA_LINHA.sub("\n", texto)
    return convertido if convertido.endswith("\n") else convertido + " "


@skill("digitar_texto")
def digitar_texto(
    texto: Annotated[
        str, Field(description="Texto a digitar na janela em foco.", min_length=1, max_length=2000)
    ],
) -> SkillResult:
    """Digita um texto na janela que está em foco (como se fosse pelo teclado)."""
    winapi.digitar(texto)
    return SkillResult(True, "Texto digitado")


@skill("iniciar_ditado")
def iniciar_ditado(ctx: SkillContext) -> SkillResult:
    """Entra no modo ditado: tudo o que o usuário falar é digitado até ele dizer 'fim do ditado'."""
    if ctx.controle is None or not ctx.controle.iniciar_ditado():
        return SkillResult(False, "O ditado só funciona no modo voz.")
    return SkillResult(
        True, "Modo ditado ligado. Clique onde quer escrever e fale. Diga fim do ditado para sair"
    )
