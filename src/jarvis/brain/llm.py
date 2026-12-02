"""Interface comum dos provedores de LLM e a cadeia de fallback.

O resto do sistema só conhece `Evento`s (pedaço de texto ou chamadas de
ferramenta). Qual provedor respondeu é detalhe interno daqui.
"""

from __future__ import annotations

import asyncio
import logging
import time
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


class LLMErroTamanho(LLMErroDefinitivo):
    """O pedido não cabe neste provedor (HTTP 413). Pedidos menores continuam valendo."""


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
    # Provedor que esgotou as tentativas "descansa" e vai para o fim da fila nas
    # próximas perguntas. Sem isso, com o Gemini fora do ar (503 o dia todo nos
    # testes), CADA pergunta esperava os timeouts dele: uma resposta levou 80 s.
    DESCANSO_S = 120.0  # queda, timeout, 503
    DESCANSO_DEFINITIVO_S = 1800.0  # chave inválida, modelo que não existe mais
    DESCANSO_MAXIMO_S = 600.0

    def __init__(
        self,
        provedores: Sequence[ProvedorLLM],
        max_tentativas: int = 2,
        espera_base_s: float = 1.0,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        self.provedores = list(provedores)
        self.max_tentativas = max_tentativas
        self.espera_base_s = espera_base_s
        self._dormir = dormir
        self._relogio = relogio
        self._descansa_ate: dict[str, float] = {}
        self.ultimo_provedor: str | None = None

    def disponiveis(self) -> list[str]:
        return [p.nome for p in self.provedores if p.disponivel()]

    def descansando(self) -> list[str]:
        agora = self._relogio()
        return [nome for nome, ate in self._descansa_ate.items() if ate > agora]

    def _descansar(self, nome: str, erro: LLMErro) -> None:
        pedida = getattr(erro, "espera_s", None)
        if isinstance(erro, LLMErroDefinitivo):
            duracao = self.DESCANSO_DEFINITIVO_S
        elif pedida:
            # Limite por minuto (429): o próprio provedor diz quando volta.
            duracao = max(5.0, pedida)
        else:
            duracao = self.DESCANSO_S
        duracao = min(duracao, self.DESCANSO_DEFINITIVO_S)
        self._descansa_ate[nome] = self._relogio() + duracao
        log.info("LLM %s descansa por %.0f s", nome, duracao)

    def _em_ordem(self) -> list[ProvedorLLM]:
        """Quem está descansando vai para o fim da fila (e não some: se todos
        falharam há pouco, ainda vale tentar em vez de desistir)."""
        descansando = set(self.descansando())
        prontos = [p for p in self.provedores if p.nome not in descansando]
        return prontos + [p for p in self.provedores if p.nome in descansando]

    async def stream(
        self, mensagens: list[Mensagem], ferramentas: list[dict[str, Any]]
    ) -> AsyncIterator[Evento]:
        falhas: list[str] = []
        for provedor in self._em_ordem():
            if not provedor.disponivel():
                continue
            for tentativa in range(self.max_tentativas):
                emitiu = False
                try:
                    async for evento in provedor.stream(mensagens, ferramentas):
                        emitiu = True
                        yield evento
                    self.ultimo_provedor = provedor.nome
                    self._descansa_ate.pop(provedor.nome, None)
                    return
                except LLMErro as erro:
                    if emitiu:
                        raise LLMErro(f"{provedor.nome} caiu no meio da resposta") from erro
                    log.warning(
                        "LLM %s falhou (tentativa %d): %s", provedor.nome, tentativa + 1, erro
                    )
                    falhas.append(f"{provedor.nome}: {erro}")
                    if isinstance(erro, LLMErroTamanho):
                        break  # sem descanso: o provedor está bem
                    ultima = tentativa == self.max_tentativas - 1
                    pedida = getattr(erro, "espera_s", None)
                    # Esperar 20 s calado é pior do que usar outro provedor.
                    muito_longa = pedida is not None and pedida > self.ESPERA_MAXIMA_S
                    if isinstance(erro, LLMErroDefinitivo) or ultima or muito_longa:
                        self._descansar(provedor.nome, erro)
                        break
                    espera = self.espera_base_s * 2**tentativa
                    if pedida is not None:
                        espera = max(espera, pedida)
                    await self._dormir(espera)
        raise LLMErro("Nenhum provedor de LLM respondeu. " + "; ".join(falhas))
