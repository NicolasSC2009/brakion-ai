"""Interface comum dos provedores de LLM e a cadeia de fallback.

O resto do sistema só conhece `Evento`s (pedaço de texto ou chamadas de
ferramenta). Qual provedor respondeu é detalhe interno daqui.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

log = logging.getLogger(__name__)

Mensagem = dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    nome: str
    argumentos: str  # JSON em texto, exatamente como o LLM mandou


@dataclass(frozen=True)
class TextoParcial:
    texto: str


@dataclass(frozen=True)
class ChamadasFerramenta:
    chamadas: list[ToolCall]


Evento = TextoParcial | ChamadasFerramenta


class LLMErro(Exception):
    """Falha que encerra a tentativa no provedor atual."""


class LLMErroTransitorio(LLMErro):
    """Vale tentar de novo no mesmo provedor (rate limit, timeout, queda de rede)."""


class LLMErroDefinitivo(LLMErro):
    """Não adianta repetir no mesmo provedor (chave inválida, modelo inexistente)."""


class ProvedorLLM(Protocol):
    nome: str

    def disponivel(self) -> bool: ...

    def stream(
        self, mensagens: list[Mensagem], ferramentas: list[dict[str, Any]]
    ) -> AsyncIterator[Evento]: ...


class LLMComFallback:
    """Tenta os provedores em ordem, com retry e backoff exponencial.

    Só dá para trocar de provedor ANTES de o primeiro evento sair: depois que
    parte da resposta já foi mostrada/falada, trocar geraria uma resposta
    remendada de dois modelos diferentes. Nesse caso o erro sobe.
    """

    def __init__(
        self,
        provedores: Sequence[ProvedorLLM],
        max_tentativas: int = 2,
        espera_base_s: float = 1.0,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.provedores = list(provedores)
        self.max_tentativas = max_tentativas
        self.espera_base_s = espera_base_s
        self._dormir = dormir
        self.ultimo_provedor: str | None = None

    def disponiveis(self) -> list[str]:
        return [p.nome for p in self.provedores if p.disponivel()]

    async def stream(
        self, mensagens: list[Mensagem], ferramentas: list[dict[str, Any]]
    ) -> AsyncIterator[Evento]:
        falhas: list[str] = []
        for provedor in self.provedores:
            if not provedor.disponivel():
                continue
            for tentativa in range(self.max_tentativas):
                emitiu = False
                try:
                    async for evento in provedor.stream(mensagens, ferramentas):
                        emitiu = True
                        yield evento
                    self.ultimo_provedor = provedor.nome
                    return
                except LLMErro as erro:
                    if emitiu:
                        raise LLMErro(f"{provedor.nome} caiu no meio da resposta") from erro
                    log.warning(
                        "LLM %s falhou (tentativa %d): %s", provedor.nome, tentativa + 1, erro
                    )
                    falhas.append(f"{provedor.nome}: {erro}")
                    ultima = tentativa == self.max_tentativas - 1
                    if isinstance(erro, LLMErroDefinitivo) or ultima:
                        break
                    await self._dormir(self.espera_base_s * 2**tentativa)
        raise LLMErro("Nenhum provedor de LLM respondeu. " + "; ".join(falhas))
