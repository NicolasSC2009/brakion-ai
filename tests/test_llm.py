from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from jarvis.brain.llm import (
    ChamadasFerramenta,
    LLMComFallback,
    LLMErro,
    LLMErroDefinitivo,
    LLMErroTransitorio,
    TextoParcial,
    ToolCall,
)
from jarvis.brain.openai_compat import AcumuladorToolCalls, ProvedorOpenAICompat
from tests.conftest import ProvedorFalso, sem_espera


async def _coletar(llm: LLMComFallback) -> list:
    return [e async for e in llm.stream([{"role": "user", "content": "oi"}], [])]


async def test_usa_o_primeiro_provedor() -> None:
    a = ProvedorFalso("a", [[TextoParcial("olá")]])
    b = ProvedorFalso("b", [[TextoParcial("não devia")]])
    llm = LLMComFallback([a, b], dormir=sem_espera)
    assert await _coletar(llm) == [TextoParcial("olá")]
    assert llm.ultimo_provedor == "a"
    assert b.chamadas == []


async def test_pula_provedor_sem_chave() -> None:
    a = ProvedorFalso("a", [], disponivel=False)
    b = ProvedorFalso("b", [[TextoParcial("ok")]])
    llm = LLMComFallback([a, b], dormir=sem_espera)
    assert await _coletar(llm) == [TextoParcial("ok")]
    assert llm.disponiveis() == ["b"]


async def test_retry_em_erro_transitorio_com_backoff() -> None:
    esperas: list[float] = []

    async def dormir(s: float) -> None:
        esperas.append(s)

    a = ProvedorFalso("a", [LLMErroTransitorio("429"), [TextoParcial("ok")]])
    llm = LLMComFallback([a], max_tentativas=2, espera_base_s=1.0, dormir=dormir)
    assert await _coletar(llm) == [TextoParcial("ok")]
    assert esperas == [1.0]


async def test_fallback_depois_das_tentativas() -> None:
    a = ProvedorFalso("a", [LLMErroTransitorio("x"), LLMErroTransitorio("x")])
    b = ProvedorFalso("b", [[TextoParcial("ollama aqui")]])
    llm = LLMComFallback([a, b], max_tentativas=2, dormir=sem_espera)
    assert await _coletar(llm) == [TextoParcial("ollama aqui")]
    assert len(a.chamadas) == 2
    assert llm.ultimo_provedor == "b"


async def test_erro_definitivo_nao_repete_no_mesmo_provedor() -> None:
    a = ProvedorFalso("a", [LLMErroDefinitivo("401")])
    b = ProvedorFalso("b", [[TextoParcial("ok")]])
    llm = LLMComFallback([a, b], max_tentativas=3, dormir=sem_espera)
    await _coletar(llm)
    assert len(a.chamadas) == 1


async def test_todos_falham() -> None:
    a = ProvedorFalso("a", [LLMErroDefinitivo("401")])
    llm = LLMComFallback([a], dormir=sem_espera)
    with pytest.raises(LLMErro, match="Nenhum provedor"):
        await _coletar(llm)


async def test_queda_no_meio_nao_troca_de_provedor() -> None:
    a = ProvedorFalso("a", [[TextoParcial("começo"), LLMErroTransitorio("caiu")]])
    b = ProvedorFalso("b", [[TextoParcial("outro")]])
    llm = LLMComFallback([a, b], dormir=sem_espera)
    with pytest.raises(LLMErro, match="no meio"):
        await _coletar(llm)
    assert b.chamadas == []


def _delta(index, id=None, nome=None, args=None):
    return NS(index=index, id=id, function=NS(name=nome, arguments=args))


def test_acumulador_junta_pedacos_por_index() -> None:
    acc = AcumuladorToolCalls()
    acc.adicionar([_delta(0, "c1", "abrir_site", '{"si')])
    acc.adicionar([_delta(0, None, None, 'te": "youtube"}')])
    acc.adicionar([_delta(1, "c2", "hora_atual", "")])
    assert acc.finalizar() == [
        ToolCall("c1", "abrir_site", '{"site": "youtube"}'),
        ToolCall("c2", "hora_atual", "{}"),
    ]


def test_acumulador_index_repetido_com_id_novo_abre_outra_chamada() -> None:
    # Comportamento observado em provedores que mandam cada chamada inteira.
    acc = AcumuladorToolCalls()
    acc.adicionar([_delta(0, "a", "hora_atual", "{}")])
    acc.adicionar([_delta(0, "b", "data_atual", "{}")])
    assert [c.nome for c in acc.finalizar()] == ["hora_atual", "data_atual"]


def test_acumulador_sem_index() -> None:
    acc = AcumuladorToolCalls()
    acc.adicionar([_delta(None, "a", "hora_atual", "{}"), _delta(None, "b", "data_atual", "{}")])
    assert [c.id for c in acc.finalizar()] == ["a", "b"]


class _ClienteFalso:
    """Imita `AsyncOpenAI().chat.completions.create(stream=True)`."""

    def __init__(self, chunks):
        self.chunks = chunks
        self.parametros = None
        self.chat = NS(completions=NS(create=self._criar))

    async def _criar(self, **parametros):
        self.parametros = parametros

        async def gerar():
            for c in self.chunks:
                yield c

        return gerar()


def _chunk(content=None, tool_calls=None):
    return NS(choices=[NS(delta=NS(content=content, tool_calls=tool_calls))])


async def test_provedor_openai_compat_converte_stream() -> None:
    cliente = _ClienteFalso(
        [
            _chunk(content="Abrindo"),
            NS(choices=[]),  # chunk de uso/estatística, sem choices
            _chunk(tool_calls=[_delta(0, "c1", "abrir_site", '{"site":"github"}')]),
        ]
    )
    p = ProvedorOpenAICompat("groq", "http://x", "m", "chave", True, cliente=cliente)
    ferramentas = [{"type": "function", "function": {"name": "abrir_site"}}]
    eventos = [e async for e in p.stream([{"role": "user", "content": "oi"}], ferramentas)]
    assert eventos == [
        TextoParcial("Abrindo"),
        ChamadasFerramenta([ToolCall("c1", "abrir_site", '{"site":"github"}')]),
    ]
    assert cliente.parametros["stream"] is True
    assert cliente.parametros["tools"] == ferramentas


async def test_esforco_de_raciocinio_so_vai_quando_configurado() -> None:
    mensagens = [{"role": "user", "content": "oi"}]
    com = _ClienteFalso([])
    p = ProvedorOpenAICompat("g", "u", "m", "k", True, esforco_raciocinio="low", cliente=com)
    _ = [e async for e in p.stream(mensagens, [])]
    assert com.parametros["reasoning_effort"] == "low"
    assert "tools" not in com.parametros

    sem = _ClienteFalso([])
    p = ProvedorOpenAICompat("o", "u", "m", None, False, cliente=sem)
    _ = [e async for e in p.stream(mensagens, [])]
    assert "reasoning_effort" not in sem.parametros


def test_disponibilidade_por_chave() -> None:
    cliente = _ClienteFalso([])
    assert not ProvedorOpenAICompat("groq", "u", "m", None, True, cliente=cliente).disponivel()
    assert ProvedorOpenAICompat("ollama", "u", "m", None, False, cliente=cliente).disponivel()
