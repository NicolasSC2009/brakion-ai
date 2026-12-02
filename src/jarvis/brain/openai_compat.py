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
    LLMErroTamanho,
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
        self._chamadas: list[dict[str, Any]] = []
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
                self._chamadas.append({"id": "", "nome": "", "argumentos": "", "extra": {}})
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
            # Campos fora do padrão OpenAI (ex.: assinatura de raciocínio do Gemini)
            # precisam voltar intactos na mensagem seguinte.
            extras = getattr(delta, "model_extra", None)
            if isinstance(extras, dict):
                atual["extra"].update(extras)

    def __bool__(self) -> bool:
        return bool(self._chamadas)

    def finalizar(self) -> list[ToolCall]:
        return [
            ToolCall(
                id=c["id"] or f"chamada_{i}",
                nome=c["nome"],
                argumentos=c["argumentos"] or "{}",
                extra=dict(c["extra"]),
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
        self._eh_gemini = "generativelanguage.googleapis.com" in base_url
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
        if self._eh_gemini:
            mensagens = preparar_para_gemini(mensagens)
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
            raise LLMErroTransitorio(_descrever(erro), _retry_after(erro)) from erro
        except openai.APIError as erro:
            if getattr(erro, "status_code", None) == 413:
                raise LLMErroTamanho(_descrever(erro)) from erro
            # 401 (chave inválida), 404 (modelo não existe), 400 (pedido rejeitado)...
            raise LLMErroDefinitivo(_descrever(erro)) from erro

        if acumulador:
            yield ChamadasFerramenta(acumulador.finalizar())


# Valor documentado pelo Google para chamadas de ferramenta que vieram de outro
# modelo (sem assinatura de raciocínio do Gemini).
ASSINATURA_EXTERNA = "skip_thought_signature_validator"


def preparar_para_gemini(mensagens: list[Mensagem]) -> list[Mensagem]:
    """Põe a assinatura "externa" nas chamadas de ferramenta que não têm a do Gemini.

    Acontece quando o Groq chama uma ferramenta e o Gemini assume a rodada
    seguinte (ex.: o Groq bateu o limite no meio da resposta). Sem isso o
    Gemini 3.x responde HTTP 400.
    """
    preparadas: list[Mensagem] = []
    for mensagem in mensagens:
        chamadas = mensagem.get("tool_calls")
        if not chamadas:
            preparadas.append(mensagem)
            continue
        novas = []
        for chamada in chamadas:
            if "extra_content" not in chamada:
                chamada = {
                    **chamada,
                    "extra_content": {"google": {"thought_signature": ASSINATURA_EXTERNA}},
                }
            novas.append(chamada)
        preparadas.append({**mensagem, "tool_calls": novas})
    return preparadas


def _retry_after(erro: Exception) -> float | None:
    """Segundos pedidos pelo provedor no cabeçalho Retry-After (o Groq informa no 429)."""
    resposta = getattr(erro, "response", None)
    valor = resposta.headers.get("retry-after") if resposta is not None else None
    try:
        return float(valor) if valor is not None else None
    except ValueError:
        return None


def _descrever(erro: Exception) -> str:
    """Descrição curta para log, sem despejar o corpo da requisição."""
    status = getattr(erro, "status_code", None)
    return f"{type(erro).__name__}" + (f" (HTTP {status})" if status else "")
