"""Atalhos locais: resolve comandos simples e frequentes sem chamar o LLM.

Isso corta a latência de "que horas são" de ~1-2 s (ida e volta ao LLM)
para alguns milissegundos e economiza a cota gratuita da API.

As regras casam a frase INTEIRA de propósito: "que horas são em Tóquio"
não casa e vai para o LLM, que entende o pedido completo.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from typing import Any

from jarvis.skills.base import SkillResult
from jarvis.skills.web import buscar_favorito, normalizar_nome


@dataclass(frozen=True)
class IntentLocal:
    skill: str
    args: dict[str, Any] = field(default_factory=dict)


_PONTUACAO = str.maketrans("", "", string.punctuation + "¿¡")

_HORA = re.compile(
    r"^(?:(?:me )?(?:diz|diga|fala|fale|informa) )?"
    r"(?:que horas sao|que hora e|qual (?:e )?a hora|(?:a|as) horas?)(?: agora)?$"
)
_DATA = re.compile(
    r"^(?:que dia (?:e )?hoje|hoje e que dia|qual (?:e )?a data(?: de hoje)?"
    r"|qual (?:e )?o dia de hoje|que dia e hoje)$"
)
_ABRIR = re.compile(
    r"^(?:abre|abrir|abra|entra no|entra na|vai no|vai na) "
    r"(?:o |a )?(?:site (?:do |da |de )?)?(?P<alvo>.+)$"
)


def normalizar_comando(texto: str, nome_assistente: str = "jarvis") -> str:
    """Minúsculas, sem acento, sem pontuação e sem o nome do assistente no início."""
    texto = normalizar_nome(texto.translate(_PONTUACAO))
    nome = re.escape(normalizar_nome(nome_assistente))
    # Tira a chamada do começo: "hey jarvis", "ei jarvis", "oi jarvis", "jarvis".
    # O Whisper às vezes escreve "hey" como "ei", "hei" ou "rei".
    texto = re.sub(rf"^(?:(?:hey|hei|ei|oi|ola|rei)\s+)?{nome}(?:\s+|$)", "", texto)
    return texto.strip()


def detectar_intent(
    texto: str, favoritos: dict[str, str], nome_assistente: str = "jarvis"
) -> IntentLocal | None:
    comando = normalizar_comando(texto, nome_assistente)
    if _HORA.match(comando):
        return IntentLocal("hora_atual")
    if _DATA.match(comando):
        return IntentLocal("data_atual")
    abrir = _ABRIR.match(comando)
    # Só atalha favoritos conhecidos; "abre o site da faculdade" vai para o LLM.
    if abrir and buscar_favorito(abrir.group("alvo"), favoritos):
        return IntentLocal("abrir_site", {"site": abrir.group("alvo")})
    return None


def resposta_local(intent: IntentLocal, resultado: SkillResult, tratamento: str) -> str:
    """Monta a frase falada para um atalho local, no mesmo tom do LLM."""
    if not resultado.ok:
        return f"Desculpe, {tratamento}. {resultado.mensagem}."
    if intent.skill == "abrir_site":
        return f"Pronto, {tratamento}. {_maiuscula(resultado.mensagem)}."
    return f"{resultado.mensagem}, {tratamento}."


def _maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]
