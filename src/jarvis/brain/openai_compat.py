"""Cliente único para Groq, Gemini e Ollama.

Os três expõem um endpoint compatível com a API de chat da OpenAI, então
um só cliente (o SDK `openai`, apontando para `base_url` diferentes) cobre
todos, inclusive streaming e tool calling. Trocar de provedor vira só
configuração.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

import openai
from openai import AsyncOpenAI

from jarvis.brain.llm import (
    ChamadasFerramenta,
    Evento,
    LLMErroDefinitivo,
    LLMErroTransitorio,
    Mensagem,
    TextoParcial,
    ToolCall,
)

log = logging.getLogger(__name__)


class AcumuladorToolCalls:
    """Junta os pedaços de tool calls que chegam espalhados no streaming.

    Cada chunk traz um pedaço (o id e o nome no primeiro, os argumentos aos
    poucos). O `index` diz a qual chamada o pedaço pertence. Alguns provedores
    (o Gemini, por exemplo) mandam cada chamada inteira de uma vez e às vezes
    repetem o mesmo index; por isso um id novo num index já usado abre outra chamada.
    """

    def __init__(self) -> None:
        self._chamadas: list[dict[str, str]] = []
        self._por_index: dict[int, int] = {}

    def adicionar(self, deltas: list[Any]) -> None:
        for delta in deltas:
            funcao = getattr(delta, "function", None)
            novo_id = getattr(delta, "id", None)
            index = getattr(delta, "index", None)

            posicao = self._por_index.get(index) if index is not None else None
            if posicao is not None:
                atual = self._chamadas[posicao]
                if novo_id and atual["id"] and novo_id != atual["id"]:
                    posicao = None
            if posicao is None:
                self._chamadas.append({"id": "", "nome": "", "argumentos": ""})
                posicao = len(self._chamadas) - 1
                if index is not None:
                    self._por_index[index] = posicao

            atual = self._chamadas[posicao]
            if novo_id:
                atual["id"] = novo_id
            if funcao is not None:
                if getattr(funcao, "name", None):
                    atual["nome"] += funcao.name
                if getattr(funcao, "arguments", None):
                    atual["argumentos"] += funcao.arguments

    def __bool__(self) -> bool:
        return bool(self._chamadas)

    def finalizar(self) -> list[ToolCall]:
        return [
            ToolCall(
                id=c["id"] or f"chamada_{i}",
                nome=c["nome"],
                argumentos=c["argumentos"] or "{}",
            )
            for i, c in enumerate(self._chamadas)
            if c["nome"]
        ]


class ProvedorOpenAICompat:
    def __init__(
        self,
        nome: str,
        base_url: str,
        modelo: str,
        api_key: str | None,
        precisa_chave: bool,
        temperatura: float = 0.6,
        timeout_s: float = 20,
        esforco_raciocinio: str | None = None,
        cliente: Any = None,
    ) -> None:
        self.nome = nome
        self.modelo = modelo
        self.temperatura = temperatura
        self.esforco_raciocinio = esforco_raciocinio
        self._disponivel = api_key is not None or not precisa_chave
        # max_retries=0: quem decide retry e fallback é o LLMComFallback.
        self._cliente = cliente or AsyncOpenAI(
            base_url=base_url,
            api_key=api_key or "sem-chave",
            timeout=timeout_s,
            max_retries=0,
        )

    def disponivel(self) -> bool:
        return self._disponivel

    async def stream(
        self, mensagens: list[Mensagem], ferramentas: list[dict[str, Any]]
    ) -> AsyncIterator[Evento]:
        parametros: dict[str, Any] = {
            "model": self.modelo,
            "messages": mensagens,
            "stream": True,
            "temperature": self.temperatura,
        }
        if ferramentas:
            parametros["tools"] = ferramentas
        if self.esforco_raciocinio:
            # Modelos que "pensam" antes de responder (gpt-oss, Gemini 3.x) ficam
            # muito mais lentos no padrão; para um assistente de voz, "low" basta.
            parametros["reasoning_effort"] = self.esforco_raciocinio

        acumulador = AcumuladorToolCalls()
        try:
            resposta = await self._cliente.chat.completions.create(**parametros)
            async for chunk in resposta:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta is None:
                    continue
                if delta.content:
                    yield TextoParcial(delta.content)
                if delta.tool_calls:
                    acumulador.adicionar(delta.tool_calls)
        except (
            openai.RateLimitError,
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.InternalServerError,
        ) as erro:
            raise LLMErroTransitorio(_descrever(erro)) from erro
        except openai.APIError as erro:
            # 401 (chave inválida), 404 (modelo não existe), 400 (pedido rejeitado)...
            raise LLMErroDefinitivo(_descrever(erro)) from erro

        if acumulador:
            yield ChamadasFerramenta(acumulador.finalizar())


def _descrever(erro: Exception) -> str:
    """Descrição curta para log, sem despejar o corpo da requisição."""
    status = getattr(erro, "status_code", None)
    return f"{type(erro).__name__}" + (f" (HTTP {status})" if status else "")
