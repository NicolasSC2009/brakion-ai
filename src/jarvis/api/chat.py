"""Uma conversa do app ligada ao cérebro existente.

- Cada conversa tem o seu `Assistente` (canal "chat"), com a memória curta
  reconstruída do banco ao ser aberta: fechar o app não perde o contexto.
- As ferramentas passam pelo MESMO registro de skills (validação, confirmação,
  erros amigáveis); `RegistroComEventos` só avisa o app quando cada uma começa e
  termina, para a tela mostrar o que está acontecendo no computador.
- A confirmação de ações sensíveis vira um diálogo na tela. Sem resposta no
  tempo limite, vale "não".
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from jarvis.api.armazem import Armazem
from jarvis.core.assistant import Assistente
from jarvis.skills.registry import SkillRegistry

log = logging.getLogger(__name__)

Emitir = Callable[[dict[str, Any]], Awaitable[None]]
Confirmar = Callable[[str], Awaitable[bool]]


class RegistroComEventos:
    """Mesmo registro de skills; só avisa o app antes e depois de cada ferramenta."""

    def __init__(self, registro: SkillRegistry) -> None:
        self._registro = registro
        self.emitir: Emitir | None = None
        self._contador = 0
        # O que rodou na resposta atual (vai junto com a mensagem salva).
        self.atividade: list[dict[str, Any]] = []

    def listar(self):
        return self._registro.listar()

    def obter(self, nome: str):
        return self._registro.obter(nome)

    async def executar(self, nome: str, argumentos: Any, ctx: Any):
        self._contador += 1
        id_ = self._contador
        skill = self._registro.obter(nome)
        descricao = skill.descricao.splitlines()[0] if skill else nome
        await self._avisar(
            {
                "tipo": "ferramenta",
                "id": id_,
                "nome": nome,
                "descricao": descricao,
                "estado": "inicio",
            }
        )
        resultado = await self._registro.executar(nome, argumentos, ctx)
        self.atividade.append(
            {
                "id": id_,
                "nome": nome,
                "estado": "fim",
                "ok": resultado.ok,
                "mensagem": resultado.mensagem[:300],
            }
        )
        await self._avisar(
            {
                "tipo": "ferramenta",
                "id": id_,
                "nome": nome,
                "estado": "fim",
                "ok": resultado.ok,
                "mensagem": resultado.mensagem[:300],
            }
        )
        return resultado

    async def _avisar(self, evento: dict[str, Any]) -> None:
        if self.emitir is not None:
            try:
                await self.emitir(evento)
            except Exception:  # o app fechou no meio: a ferramenta segue mesmo assim
                log.debug("Não consegui avisar o app: %s", evento.get("nome"))


class SessaoChat:
    def __init__(
        self,
        conversa_id: int,
        armazem: Armazem,
        criar_assistente: Callable[..., Assistente],
        registro: SkillRegistry,
        max_trocas: int,
        **extras: Any,
    ) -> None:
        """`extras` vão para o criar_assistente (ex.: canal="code", contexto_extra=...)."""
        self.conversa_id = conversa_id
        self.armazem = armazem
        self.registro = RegistroComEventos(registro)
        self._confirmar: Confirmar | None = None
        self.assistente = criar_assistente(
            registro=self.registro, confirmar=self._confirmar_na_tela, **extras
        )
        self._reconstruir_memoria(max_trocas)

    def _reconstruir_memoria(self, max_trocas: int) -> None:
        """Pares pergunta/resposta das últimas trocas desta conversa."""
        mensagens = self.armazem.listar_mensagens(self.conversa_id, limite=max_trocas * 2 + 1)
        pendente = None
        for mensagem in mensagens:
            if mensagem.status != "ok":
                pendente = None
                continue
            if mensagem.papel == "usuario":
                pendente = mensagem.conteudo
            elif pendente is not None:
                self.assistente.memoria.adicionar_troca(
                    [
                        {"role": "user", "content": pendente},
                        {"role": "assistant", "content": mensagem.conteudo},
                    ]
                )
                pendente = None

    async def _confirmar_na_tela(self, pergunta: str) -> bool:
        if self._confirmar is None:
            return False
        return await self._confirmar(pergunta)

    async def responder(self, texto: str, emitir: Emitir, confirmar: Confirmar) -> str:
        """Grava a pergunta, roda o cérebro e grava a resposta. Devolve a resposta."""
        self.registro.emitir = emitir
        self.registro.atividade = []
        self._confirmar = confirmar
        partes: list[str] = []
        try:
            async for pedaco in self.assistente.responder(texto):
                partes.append(pedaco)
                await emitir({"tipo": "resposta", "texto": pedaco})
        finally:
            self.registro.emitir = None
            self._confirmar = None
        return "".join(partes).strip()


class Confirmacoes:
    """Perguntas de confirmação em aberto, esperando o clique do usuário."""

    def __init__(self, emitir: Emitir, tempo_limite_s: float = 60.0) -> None:
        self._emitir = emitir
        self._tempo_limite_s = tempo_limite_s
        self._pendentes: dict[int, asyncio.Future[bool]] = {}
        self._contador = 0

    async def perguntar(self, pergunta: str) -> bool:
        self._contador += 1
        id_ = self._contador
        futuro: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pendentes[id_] = futuro
        await self._emitir({"tipo": "confirmar", "id": id_, "pergunta": pergunta})
        try:
            return await asyncio.wait_for(futuro, self._tempo_limite_s)
        except TimeoutError:
            await self._emitir({"tipo": "confirmacao_expirou", "id": id_})
            return False
        finally:
            self._pendentes.pop(id_, None)

    def responder(self, id_: int, resposta: bool) -> bool:
        futuro = self._pendentes.get(id_)
        if futuro is None or futuro.done():
            return False
        futuro.set_result(resposta is True)  # só um True explícito confirma
        return True

    def cancelar_todas(self) -> None:
        for futuro in self._pendentes.values():
            if not futuro.done():
                futuro.set_result(False)
