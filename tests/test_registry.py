from __future__ import annotations

from typing import Annotated, Literal

import pytest
from pydantic import Field

from jarvis.skills.base import Risco, SkillContext, SkillResult, skill
from jarvis.skills.registry import REGISTRO, SkillRegistry


@pytest.fixture
def registro() -> SkillRegistry:
    reg = SkillRegistry()

    @skill("somar", registro=reg)
    def somar(a: Annotated[int, Field(description="primeiro")], b: int = 1) -> SkillResult:
        """Soma dois números."""
        return SkillResult(True, str(a + b))

    @skill("perigosa", registro=reg, risco=Risco.ALTO, requer_confirmacao=True)
    async def perigosa(ctx: SkillContext) -> str:
        """Faz algo sensível."""
        return "executada"

    @skill("quebrada", registro=reg)
    def quebrada() -> str:
        """Sempre falha."""
        raise RuntimeError("detalhe interno")

    @skill("escolha", registro=reg)
    def escolha(onde: Literal["a", "b"]) -> str:
        """Escolhe."""
        return onde

    return reg


def test_schema_gerado_das_type_hints(registro: SkillRegistry) -> None:
    tool = registro.obter("somar").para_openai()
    assert tool["type"] == "function"
    funcao = tool["function"]
    assert funcao["name"] == "somar"
    assert funcao["description"] == "Soma dois números."
    params = funcao["parameters"]
    assert params["type"] == "object"
    assert params["properties"]["a"] == {"type": "integer", "description": "primeiro"}
    assert params["required"] == ["a"]
    assert params["additionalProperties"] is False
    assert "title" not in params and "title" not in params["properties"]["a"]


def test_ctx_nao_aparece_no_schema(registro: SkillRegistry) -> None:
    assert registro.obter("perigosa").schema()["properties"] == {}


async def test_executa_com_argumentos_json(registro: SkillRegistry, cfg) -> None:
    resultado = await registro.executar("somar", '{"a": 2, "b": 3}', SkillContext(cfg))
    assert resultado.ok and resultado.mensagem == "5"


@pytest.mark.parametrize(
    "argumentos",
    ['{"a": "dois"}', '{"b": 1}', '{"a": 1, "extra": true}', "não é json", "[1, 2]"],
)
async def test_argumentos_invalidos_sao_recusados(
    registro: SkillRegistry, cfg, argumentos: str
) -> None:
    resultado = await registro.executar("somar", argumentos, SkillContext(cfg))
    assert not resultado.ok
    assert "inválidos" in resultado.mensagem


async def test_literal_fora_da_lista_e_recusado(registro: SkillRegistry, cfg) -> None:
    resultado = await registro.executar("escolha", {"onde": "c"}, SkillContext(cfg))
    assert not resultado.ok


async def test_skill_desconhecida(registro: SkillRegistry, cfg) -> None:
    resultado = await registro.executar("rm_rf", "{}", SkillContext(cfg))
    assert not resultado.ok


async def test_confirmacao_obrigatoria_sem_canal_cancela(registro: SkillRegistry, cfg) -> None:
    resultado = await registro.executar("perigosa", {}, SkillContext(cfg, confirmar=None))
    assert not resultado.ok and "cancelada" in resultado.mensagem


async def test_confirmacao_negada_cancela(registro: SkillRegistry, cfg) -> None:
    async def nao(_: str) -> bool:
        return False

    resultado = await registro.executar("perigosa", {}, SkillContext(cfg, confirmar=nao))
    assert not resultado.ok


async def test_confirmacao_aceita_executa(registro: SkillRegistry, cfg) -> None:
    perguntas: list[str] = []

    async def sim(pergunta: str) -> bool:
        perguntas.append(pergunta)
        return True

    resultado = await registro.executar("perigosa", {}, SkillContext(cfg, confirmar=sim))
    assert resultado.ok and resultado.mensagem == "executada"
    assert perguntas


async def test_excecao_vira_mensagem_sem_detalhes(registro: SkillRegistry, cfg) -> None:
    resultado = await registro.executar("quebrada", {}, SkillContext(cfg))
    assert not resultado.ok
    assert "detalhe interno" not in resultado.mensagem


def test_nome_duplicado_e_erro() -> None:
    reg = SkillRegistry()

    @skill("x", registro=reg)
    def um() -> str:
        """Um."""
        return "1"

    with pytest.raises(ValueError):

        @skill("x", registro=reg)
        def dois() -> str:
            """Dois."""
            return "2"


def test_descoberta_registra_skills_da_f1() -> None:
    nomes = {s.nome for s in REGISTRO.listar()}
    assert {"hora_atual", "data_atual", "abrir_site", "pesquisar_web"} <= nomes
