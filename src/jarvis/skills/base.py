"""Base do sistema de skills: decorator `@skill`, contexto e resultado.

O schema JSON dos parâmetros é gerado a partir das type hints da função
(via pydantic). Assim, quem escreve uma skill declara os parâmetros uma
única vez, e o mesmo modelo serve para gerar a tool do LLM e para validar
os argumentos que o LLM manda de volta.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol, get_type_hints

from pydantic import BaseModel, ConfigDict, create_model

if TYPE_CHECKING:
    from jarvis.config import Config
    from jarvis.skills.registry import SkillRegistry


class Risco(StrEnum):
    BAIXO = "baixo"
    MEDIO = "medio"
    ALTO = "alto"


class Controle(Protocol):
    """O que a sessão (voz ou texto) oferece às skills."""

    nao_perturbe: bool

    def definir_nao_perturbe(self, ativo: bool) -> None: ...

    def iniciar_ditado(self) -> bool:
        """Entra no modo ditado. False = este modo não suporta ditado."""
        ...


@dataclass
class SkillContext:
    """O que uma skill pode usar do resto do sistema.

    Os serviços são opcionais: uma skill que precisa de um que não existe
    responde "indisponível" em vez de quebrar (útil nos testes e no modo texto).
    """

    config: Config
    # Pergunta ao usuário e devolve True se ele confirmou. None = não há como confirmar.
    confirmar: Callable[[str], Awaitable[bool]] | None = None
    # Injetável para que os testes controlem "agora".
    agora: Callable[[], datetime] = datetime.now
    banco: Any = None  # jarvis.core.db.Banco
    agendador: Any = None  # jarvis.core.scheduler.Agendador
    apps: Any = None  # jarvis.skills.apps.IndiceApps
    controle: Controle | None = None
    jogos: Any = None  # jarvis.jogos.sessao.GerenciadorJogos
    agente: Any = None  # jarvis.agentes.controlador.ControladorAgente
    dev: Any = None  # jarvis.dev.servico.ServicoDev
    pc: Any = None  # jarvis.skills.arquivos.MemoriaArquivos (criada na primeira busca)
    code: Any = None  # jarvis.api.code.ContextoCode (só no Brakion CODE)


@dataclass
class SkillResult:
    ok: bool
    # Frase curta descrevendo o resultado; vai para o LLM e pode ser falada direto.
    mensagem: str
    dados: dict[str, Any] = field(default_factory=dict)

    def para_llm(self) -> str:
        return json.dumps(
            {"ok": self.ok, "mensagem": self.mensagem, **self.dados}, ensure_ascii=False
        )


@dataclass
class Skill:
    nome: str
    descricao: str
    func: Callable[..., Any]
    modelo_args: type[BaseModel]
    usa_ctx: bool
    risco: Risco = Risco.BAIXO
    requer_confirmacao: bool = False
    pergunta_confirmacao: str | None = None

    def schema(self) -> dict[str, Any]:
        """JSON Schema dos parâmetros, sem os `title` que o pydantic adiciona.

        Os títulos só ocupam tokens e alguns provedores reclamam deles.
        """
        schema = _sem_titulos(self.modelo_args.model_json_schema())
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        return schema

    def para_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.nome,
                "description": self.descricao,
                "parameters": self.schema(),
            },
        }


def _sem_titulos(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {k: _sem_titulos(v) for k, v in valor.items() if k != "title"}
    if isinstance(valor, list):
        return [_sem_titulos(v) for v in valor]
    return valor


def skill(
    nome: str | None = None,
    *,
    descricao: str | None = None,
    risco: Risco = Risco.BAIXO,
    requer_confirmacao: bool = False,
    pergunta_confirmacao: str | None = None,
    registro: SkillRegistry | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Registra uma função como skill.

    - Parâmetros com type hint viram o schema da tool (use `Annotated[..., Field(...)]`
      para dar descrição e limites a cada um).
    - Um parâmetro chamado `ctx` recebe o `SkillContext` e não aparece no schema.
    - A descrição padrão é a docstring da função.
    - `registro` existe para os testes usarem um registro isolado.
    """

    def decorar(func: Callable[..., Any]) -> Callable[..., Any]:
        nome_final = nome or func.__name__
        dicas = get_type_hints(func, include_extras=True)
        campos: dict[str, Any] = {}
        usa_ctx = False
        for parametro in inspect.signature(func).parameters.values():
            if parametro.name == "ctx":
                usa_ctx = True
                continue
            anotacao = dicas.get(parametro.name, str)
            padrao = ... if parametro.default is inspect.Parameter.empty else parametro.default
            campos[parametro.name] = (anotacao, padrao)

        # extra="forbid": argumento que a skill não declara é erro, não é ignorado.
        modelo = create_model(  # type: ignore[call-overload]
            f"Args_{nome_final}", __config__=ConfigDict(extra="forbid"), **campos
        )
        desc = descricao or inspect.getdoc(func) or nome_final
        objeto = Skill(
            nome=nome_final,
            descricao=desc,
            func=func,
            modelo_args=modelo,
            usa_ctx=usa_ctx,
            risco=risco,
            requer_confirmacao=requer_confirmacao,
            pergunta_confirmacao=pergunta_confirmacao,
        )
        if registro is None:
            from jarvis.skills.registry import REGISTRO

            REGISTRO.registrar(objeto)
        else:
            registro.registrar(objeto)
        func.skill = objeto  # type: ignore[attr-defined]
        return func

    return decorar
