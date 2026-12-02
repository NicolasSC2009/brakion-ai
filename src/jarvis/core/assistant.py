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
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Any

from jarvis.agentes.controlador import ControladorAgente
from jarvis.brain import roteador
from jarvis.brain.llm import ChamadasFerramenta, LLMComFallback, LLMErro, TextoParcial
from jarvis.brain.memory import MemoriaCurta
from jarvis.brain.prompt import montar_prompt_sistema
from jarvis.config import Config
from jarvis.core.intents import (
    detectar_comando_especial,
    detectar_intent,
    detectar_sequencia,
    resposta_local,
    resposta_sequencia,
)
from jarvis.core.metrics import Cronometro
from jarvis.core.state import Estado
from jarvis.dev.servico import ServicoDev
from jarvis.jogos.sessao import GerenciadorJogos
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
        servicos: dict[str, Any] | None = None,
        canal: str = "voz",
        contexto_extra: Callable[[], str] | None = None,
    ) -> None:
        """`servicos`: banco, agendador, apps e controle, repassados às skills.

        `canal`: "voz" (respostas curtas, sem markdown) ou "chat" (app Spike.AI).
        """
        self.cfg = cfg
        self.canal = canal
        # Texto acrescentado ao prompt a cada pergunta (ex.: o projeto aberto no Spike CODE).
        self.contexto_extra = contexto_extra
        self.llm = llm
        self.registro = registro
        self.memoria = MemoriaCurta(cfg.memoria.max_trocas)
        self.estado = Estado.OCIOSO
        self._agora = agora
        servicos = dict(servicos or {})
        # Os jogos não dependem de nada externo: o assistente sempre tem um gerenciador.
        servicos.setdefault("jogos", GerenciadorJogos())
        servicos.setdefault("agente", ControladorAgente())
        servicos.setdefault("dev", ServicoDev(cfg.programacao))
        self.ctx = SkillContext(config=cfg, confirmar=confirmar, agora=agora, **servicos)
        self.jogos: GerenciadorJogos = self.ctx.jogos
        self.ultimo_cronometro: Cronometro | None = None
        self.ultima_resposta = ""
        self._categorias_anteriores: set[str] = set()

    def _fatos(self) -> list[str]:
        if self.ctx.banco is None:
            return []
        return [f.texto for f in self.ctx.banco.listar_fatos(limite=self.cfg.memoria.max_fatos)]

    async def responder(self, texto: str) -> AsyncIterator[str]:
        texto = texto.strip()
        if not texto:
            return
        crono = Cronometro()
        self.ultimo_cronometro = crono
        self.estado = Estado.PENSANDO
        if self.cfg.log.gravar_transcricoes:
            log.info("Usuário: %s", texto)
        trat = self.cfg.assistente.tratamento
        try:
            especial = detectar_comando_especial(texto, self.cfg.assistente.chamadas)
            if especial == "parar":
                # "Pare", "cancela": não responde nada (a fala já foi cortada na voz)
                # e, se o agente estiver jogando sozinho, ele para também.
                crono.marcar("especial")
                if self.ctx.agente is not None and self.ctx.agente.parar():
                    self.ultima_resposta = f"Parei de jogar, {trat}."
                    yield self.ultima_resposta
                return
            if especial == "repetir":
                crono.marcar("especial")
                yield self.ultima_resposta or f"Ainda não disse nada, {trat}."
                return

            if self.jogos.ativo is not None:
                # Com um jogo em andamento, a fala vai para o jogo, sem LLM:
                # "sete", "letra bê", "pedra" não são perguntas para o cérebro.
                resposta = self.jogos.jogar(texto).texto
                crono.marcar("jogo")
                self.ultima_resposta = resposta
                yield resposta
                return

            intents = None
            if self.cfg.intents_locais.ativo:
                chamadas = self.cfg.assistente.chamadas
                # Sequência primeiro: "minimiza tudo e abre os downloads" não pode virar
                # "minimizar a janela 'tudo e abre os downloads'". Ela só vale se TODAS as
                # partes forem atalhos, então "pedra, papel e tesoura" cai no atalho inteiro.
                intents = detectar_sequencia(texto, self.cfg.web.favoritos, chamadas)
                if not intents:
                    unico = detectar_intent(texto, self.cfg.web.favoritos, chamadas)
                    intents = [unico] if unico else None
            if intents:
                resultados = []
                for intent in intents:  # em ordem: "minimiza tudo e abre os downloads"
                    resultados.append(
                        await self.registro.executar(intent.skill, intent.args, self.ctx)
                    )
                if len(intents) == 1:
                    resposta = resposta_local(intents[0], resultados[0], trat)
                else:
                    resposta = resposta_sequencia(intents, resultados, trat)
                crono.marcar("intent_local")
                self.memoria.adicionar_troca(
                    [
                        {"role": "user", "content": texto},
                        {"role": "assistant", "content": resposta},
                    ]
                )
                self.ultima_resposta = resposta
                yield resposta
            else:
                falado: list[str] = []
                async for pedaco in self._responder_com_llm(texto, crono):
                    falado.append(pedaco)
                    yield pedaco
                if falado:
                    self.ultima_resposta = "".join(falado).strip()
        finally:
            crono.marcar("total")
            log.info("Tempos: %s", crono.resumo())
            self.estado = Estado.OCIOSO

    async def _responder_com_llm(self, texto: str, crono: Cronometro) -> AsyncIterator[str]:
        tratamento = self.cfg.assistente.tratamento
        turno: list[dict[str, Any]] = [{"role": "user", "content": texto}]
        # Só as ferramentas relevantes: economiza tokens (o Groq grátis tem 8 mil/min).
        if self.canal == "code":
            # O registro do Spike CODE é pequeno e todo ele é relevante: sem roteador.
            oferecidas, detectadas = list(self.registro.listar()), set()
        else:
            oferecidas, detectadas = roteador.selecionar(
                texto, self.registro.listar(), self._categorias_anteriores
            )
        self._categorias_anteriores = detectadas
        ferramentas = [s.para_openai() for s in oferecidas]
        log.info("Ferramentas oferecidas: %s", [s.nome for s in oferecidas])
        resposta_final = ""

        for rodada in range(self.cfg.llm.max_rodadas_tools):
            sistema = montar_prompt_sistema(
                self.cfg, oferecidas, self._agora(), self._fatos(), self.canal
            )
            if self.contexto_extra is not None:
                sistema += "\n\n" + self.contexto_extra()
            mensagens = [{"role": "system", "content": sistema}, *self.memoria.mensagens(), *turno]
            texto_rodada: list[str] = []
            chamadas = []
            try:
                # O texto de cada rodada é guardado até ela terminar: se a rodada
                # acabar chamando ferramenta, esse texto é descartado. Nos testes,
                # o gpt-oss escrevia "rascunho" ("… Oops… The…") antes da chamada.
                # Como o Groq gera ~500 tokens/s, esperar custa só ~0,1–0,3 s.
                async for evento in self.llm.stream(mensagens, ferramentas):
                    if isinstance(evento, TextoParcial):
                        crono.marcar("primeiro_token")
                        texto_rodada.append(evento.texto)
                    elif isinstance(evento, ChamadasFerramenta):
                        chamadas = evento.chamadas
            except LLMErro:
                log.exception("Sem resposta do LLM")
                # Nada desta troca vai para a memória: ela ficou incompleta.
                yield f"Desculpe, {tratamento}. Estou sem acesso ao meu raciocínio no momento."
                return

            if not chamadas:
                resposta_final = limpar_texto_llm("".join(texto_rodada), self.canal)
                if resposta_final:
                    yield resposta_final
                break

            mensagem_assistente: dict[str, Any] = {"role": "assistant", "content": ""}
            if chamadas:
                mensagem_assistente["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.nome, "arguments": c.argumentos},
                        **c.extra,  # ex.: assinatura de raciocínio do Gemini
                    }
                    for c in chamadas
                ]
            turno.append(mensagem_assistente)

            literal = None
            for chamada in chamadas:
                log.info("Tool: %s %s", chamada.nome, chamada.argumentos)
                resultado = await self.registro.executar(chamada.nome, chamada.argumentos, self.ctx)
                turno.append(
                    {"role": "tool", "tool_call_id": chamada.id, "content": resultado.para_llm()}
                )
                if resultado.ok and resultado.dados.get("falar_literal"):
                    literal = resultado.mensagem
            crono.marcar(f"tools_rodada_{rodada + 1}")
            if literal is not None:
                # Ex.: abertura de um jogo, que já explica as regras do jeito certo.
                # Fala como está, sem gastar outra chamada ao LLM para parafrasear.
                resposta_final = literal
                yield resposta_final
                break
        else:
            log.warning("LLM passou do limite de rodadas de ferramentas")
            resposta_final = f"Desculpe, {tratamento}, me enrolei nessa. Pode repetir?"
            yield resposta_final

        if self.llm.ultimo_provedor:
            log.info("Respondido por: %s", self.llm.ultimo_provedor)
        # Na memória fica só a pergunta e a resposta final. As chamadas de
        # ferramenta ficam de fora: gastam muitos tokens e, se outro provedor
        # assumir na próxima pergunta, o Gemini recusa chamadas feitas por outro
        # modelo (falta a assinatura dele).
        self.memoria.adicionar_troca(
            [{"role": "user", "content": texto}, {"role": "assistant", "content": resposta_final}]
        )


_SO_PONTUACAO = re.compile(r"^[\W_]*$")
# Fim de frase colado no começo de outra, sem espaço: "…senhor.O volume…".
_MENSAGENS_GRUDADAS = re.compile(r"(?<=[.!?…])(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])")


def limpar_texto_llm(texto: str, canal: str = "voz") -> str:
    """Limpa artefatos do LLM antes de falar.

    No canal "chat" (app Spike.AI) as quebras de linha são o markdown (listas,
    blocos de código): ali só tira espaços nas pontas e linhas em branco demais.

    - linhas sem nenhuma letra ("…", "...") e reticências repetidas;
    - mensagens grudadas: depois de uma ferramenta, o gpt-oss às vezes escreve
      um "comentário" e a resposta final, e o Groq entrega as duas juntas, sem
      espaço ("Pronto, senhor.Pronto, senhor."). Fica só a última, que é a final.
    """
    if canal == "chat":
        return re.sub(r"\n{3,}", "\n\n", texto).strip()
    linhas = [linha for linha in texto.splitlines() if not _SO_PONTUACAO.match(linha)]
    texto = " ".join(" ".join(linhas).split())
    texto = re.sub(r"(?:\s*(?:…|\.\.\.)){2,}", "…", texto).strip()
    partes = [p for p in _MENSAGENS_GRUDADAS.split(texto) if p.strip()]
    return partes[-1].strip() if partes else ""
