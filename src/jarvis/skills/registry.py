"""Registro central das skills: descoberta, lista de tools e execução segura.

Toda chamada vinda do LLM passa por `executar`, que é o único caminho até o
código de uma skill. É aqui que ficam as garantias de segurança: skill
desconhecida é recusada, argumento inválido é recusado, ação sensível pede
confirmação e exceção vira mensagem amigável (o stack trace vai só para o log).
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import inspect
import json
import logging
import pkgutil
from typing import Any

from pydantic import ValidationError

from jarvis.skills.base import Skill, SkillContext, SkillResult

log = logging.getLogger(__name__)

# Módulos do pacote que não contêm skills.
_IGNORAR = {"base", "registry"}


class SkillRegistry:
    def __init__(self) -> None:
        self._skills: dict[str, Skill] = {}

    def registrar(self, skill: Skill) -> None:
        existente = self._skills.get(skill.nome)
        if existente is not None and existente.func.__qualname__ != skill.func.__qualname__:
            raise ValueError(f"Já existe uma skill chamada '{skill.nome}'.")
        self._skills[skill.nome] = skill

    def obter(self, nome: str) -> Skill | None:
        return self._skills.get(nome)

    def listar(self) -> list[Skill]:
        return sorted(self._skills.values(), key=lambda s: s.nome)

    def ferramentas_openai(self) -> list[dict[str, Any]]:
        return [s.para_openai() for s in self.listar()]

    async def executar(
        self, nome: str, argumentos: str | dict[str, Any] | None, ctx: SkillContext
    ) -> SkillResult:
        skill = self._skills.get(nome)
        if skill is None:
            log.warning("LLM pediu skill inexistente: %s", nome)
            return SkillResult(False, f"Não existe a habilidade '{nome}'.")

        try:
            dados = _como_dict(argumentos)
            args = skill.modelo_args.model_validate(dados)
        except (ValueError, ValidationError) as erro:
            # ValidationError é subclasse de ValueError, mas fica explícito.
            log.warning("Argumentos inválidos para %s: %s", nome, erro)
            return SkillResult(False, f"Os argumentos para '{nome}' são inválidos.")

        if skill.requer_confirmacao:
            pergunta = skill.pergunta_confirmacao or f"Confirma a ação {nome}?"
            # A pergunta pode citar os argumentos: "Fechar o {nome}?"
            with contextlib.suppress(KeyError, IndexError, ValueError):
                pergunta = pergunta.format(**args.model_dump())
            if ctx.confirmar is None or not await ctx.confirmar(pergunta):
                log.info("Skill %s cancelada (sem confirmação)", nome)
                return SkillResult(False, "Ação cancelada: o usuário não confirmou.")

        kwargs = args.model_dump()
        if skill.usa_ctx:
            kwargs["ctx"] = ctx
        try:
            if inspect.iscoroutinefunction(skill.func):
                retorno = await skill.func(**kwargs)
            else:
                # Skills síncronas rodam numa thread para não travar o loop asyncio.
                retorno = await asyncio.to_thread(skill.func, **kwargs)
        except Exception:
            log.exception("Skill %s falhou", nome)
            return SkillResult(False, f"A habilidade '{nome}' falhou ao executar.")

        if isinstance(retorno, SkillResult):
            return retorno
        return SkillResult(True, str(retorno) if retorno is not None else "Feito.")


def _como_dict(argumentos: str | dict[str, Any] | None) -> dict[str, Any]:
    if argumentos is None or argumentos == "":
        return {}
    if isinstance(argumentos, dict):
        return argumentos
    dados = json.loads(argumentos)
    if not isinstance(dados, dict):
        raise ValueError("os argumentos precisam ser um objeto JSON")
    return dados


def descobrir_skills(pacote: str = "jarvis.skills") -> None:
    """Importa todos os módulos do pacote; o `@skill` de cada um faz o registro."""
    modulo = importlib.import_module(pacote)
    for info in pkgutil.walk_packages(modulo.__path__, prefix=f"{pacote}."):
        if info.name.rsplit(".", 1)[-1] in _IGNORAR:
            continue
        importlib.import_module(info.name)


REGISTRO = SkillRegistry()
