"""Interface comum dos provedores de LLM e a cadeia de fallback.

O resto do sistema só conhece `Evento`s (pedaço de texto ou chamadas de
ferramenta). Qual provedor respondeu é detalhe interno daqui.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)

Mensagem = dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    nome: str
    argumentos: str  # JSON em texto, exatamente como o LLM mandou
    # Campos extras do provedor que precisam voltar na próxima mensagem.
    # Ex.: o Gemini 3.x manda `extra_content.google.thought_signature` e recusa
    # (HTTP 400) a rodada seguinte se ele não for devolvido.
    extra: dict[str, Any] = field(default_factory=dict, compare=False)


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

    def __init__(self, mensagem: str, espera_s: float | None = None) -> None:
        super().__init__(mensagem)
        # Quanto o provedor pediu para esperar (cabeçalho Retry-After), se informou.
        self.espera_s = espera_s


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

    # Retry-After acima disso: troca de provedor em vez de esperar.
    ESPERA_MAXIMA_S = 4.0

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
                    espera = self.espera_base_s * 2**tentativa
                    pedida = getattr(erro, "espera_s", None)
                    if pedida is not None:
                        if pedida > self.ESPERA_MAXIMA_S:
                            # Esperar 20 s calado é pior do que usar outro provedor.
                            log.info(
                                "%s pediu %.0f s de espera; indo para o próximo",
                                provedor.nome,
                                pedida,
                            )
                            break
                        espera = max(espera, pedida)
                    await self._dormir(espera)
        raise LLMErro("Nenhum provedor de LLM respondeu. " + "; ".join(falhas))
