"""Cérebro do fluxo: recebe o texto do usuário e produz a resposta em streaming.

Fluxo de uma pergunta:
1. atalho local (regras) → executa a skill direto, sem LLM;
2. senão, LLM com tools em streaming; se ele pedir ferramentas, executamos
   pelo registry e devolvemos o resultado, até ele responder em texto;
3. a troca inteira vai para a memória curta.

A interface de saída é um async iterator de pedaços de texto. O modo texto
imprime os pedaços; na F2 o modo voz vai passar por `DivisorFrases` e falar.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Any

from jarvis.brain.llm import ChamadasFerramenta, LLMComFallback, LLMErro, TextoParcial
from jarvis.brain.memory import MemoriaCurta
from jarvis.brain.prompt import montar_prompt_sistema
from jarvis.config import Config
from jarvis.core.intents import detectar_intent, resposta_local
from jarvis.core.metrics import Cronometro
from jarvis.core.state import Estado
from jarvis.skills.base import SkillContext
from jarvis.skills.registry import REGISTRO, SkillRegistry

log = logging.getLogger(__name__)


class Assistente:
    def __init__(
        self,
        cfg: Config,
        llm: LLMComFallback,
        registro: SkillRegistry = REGISTRO,
        confirmar: Callable[[str], Awaitable[bool]] | None = None,
        agora: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.cfg = cfg
        self.llm = llm
        self.registro = registro
        self.memoria = MemoriaCurta(cfg.memoria.max_trocas)
        self.estado = Estado.OCIOSO
        self._agora = agora
        self.ctx = SkillContext(config=cfg, confirmar=confirmar, agora=agora)
        self.ultimo_cronometro: Cronometro | None = None

    async def responder(self, texto: str) -> AsyncIterator[str]:
        texto = texto.strip()
        if not texto:
            return
        crono = Cronometro()
        self.ultimo_cronometro = crono
        self.estado = Estado.PENSANDO
        if self.cfg.log.gravar_transcricoes:
            log.info("Usuário: %s", texto)
        try:
            intent = None
            if self.cfg.intents_locais.ativo:
                intent = detectar_intent(texto, self.cfg.web.favoritos, self.cfg.assistente.nome)
            if intent is not None:
                resultado = await self.registro.executar(intent.skill, intent.args, self.ctx)
                resposta = resposta_local(intent, resultado, self.cfg.assistente.tratamento)
                crono.marcar("intent_local")
                self.memoria.adicionar_troca(
                    [
                        {"role": "user", "content": texto},
                        {"role": "assistant", "content": resposta},
                    ]
                )
                yield resposta
            else:
                async for pedaco in self._responder_com_llm(texto, crono):
                    yield pedaco
        finally:
            crono.marcar("total")
            log.info("Tempos: %s", crono.resumo())
            self.estado = Estado.OCIOSO

    async def _responder_com_llm(self, texto: str, crono: Cronometro) -> AsyncIterator[str]:
        tratamento = self.cfg.assistente.tratamento
        turno: list[dict[str, Any]] = [{"role": "user", "content": texto}]
        ferramentas = self.registro.ferramentas_openai()
        ja_falou = False

        for rodada in range(self.cfg.llm.max_rodadas_tools):
            sistema = montar_prompt_sistema(self.cfg, self.registro.listar(), self._agora())
            mensagens = [{"role": "system", "content": sistema}, *self.memoria.mensagens(), *turno]
            texto_rodada: list[str] = []
            chamadas = []
            try:
                async for evento in self.llm.stream(mensagens, ferramentas):
                    if isinstance(evento, TextoParcial):
                        crono.marcar("primeiro_token")
                        # Separa o texto de rodadas diferentes (antes e depois de uma tool).
                        if not texto_rodada and ja_falou:
                            yield " "
                        texto_rodada.append(evento.texto)
                        ja_falou = True
                        yield evento.texto
                    elif isinstance(evento, ChamadasFerramenta):
                        chamadas = evento.chamadas
            except LLMErro:
                log.exception("Sem resposta do LLM")
                # Nada desta troca vai para a memória: ela ficou incompleta.
                yield f"Desculpe, {tratamento}. Estou sem acesso ao meu raciocínio no momento."
                return

            mensagem_assistente: dict[str, Any] = {
                "role": "assistant",
                "content": "".join(texto_rodada),
            }
            if chamadas:
                mensagem_assistente["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.nome, "arguments": c.argumentos},
                    }
                    for c in chamadas
                ]
            turno.append(mensagem_assistente)
            if not chamadas:
                break

            for chamada in chamadas:
                log.info("Tool: %s %s", chamada.nome, chamada.argumentos)
                resultado = await self.registro.executar(chamada.nome, chamada.argumentos, self.ctx)
                turno.append(
                    {"role": "tool", "tool_call_id": chamada.id, "content": resultado.para_llm()}
                )
            crono.marcar(f"tools_rodada_{rodada + 1}")
        else:
            log.warning("LLM passou do limite de rodadas de ferramentas")
            separador = " " if ja_falou else ""
            yield f"{separador}Desculpe, {tratamento}, me enrolei nessa. Pode repetir?"

        if self.llm.ultimo_provedor:
            log.info("Respondido por: %s", self.llm.ultimo_provedor)
        self.memoria.adicionar_troca(turno)
