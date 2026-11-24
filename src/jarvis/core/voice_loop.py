"""Modo voz: wake word, push-to-talk, barge-in e os três modos de ativação.

Duas tarefas rodam em paralelo:

1. ESCUTA (sempre, exceto com a escuta desligada): recebe cada bloco do
   microfone e decide se é hora de agir:
     - wake word "Hey Jarvis"            → pede para ouvir (e cala a fala, se houver);
     - você falando por cima do Jarvis   → barge-in (portão de eco + VAD).
2. PRINCIPAL: atende um pedido por vez:
     ouvir (VAD + Whisper) → comandos de ativação → Assistente → falar.

Os pedidos chegam por uma fila (wake word, atalho Ctrl+Alt+J ou barge-in),
então a escuta nunca espera a resposta terminar para perceber algo novo.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from jarvis import winapi
from jarvis.agentes.controlador import frase_de_fim
from jarvis.audio.bargein import PortaoEco
from jarvis.audio.capture import Bloco, Microfone, MicrofoneIndisponivel
from jarvis.audio.devices import DispositivoNaoEncontrado, resolver_dispositivo
from jarvis.audio.effects import aplicar_efeito, gerar_bipe
from jarvis.audio.playback import Reprodutor
from jarvis.audio.stt import STTComFallback, TranscritorNuvem, TranscritorWhisper, montar_prompt
from jarvis.audio.tts import (
    SintetizadorEdge,
    SintetizadorKokoro,
    SintetizadorPiper,
    TTSComFallback,
    baixar_kokoro,
    baixar_voz_piper,
)
from jarvis.audio.vad import TAMANHO_BLOCO, TAXA, SileroVAD
from jarvis.audio.wakeword import DetectorWakeWord, criar_modelo_openwakeword
from jarvis.brain.fabrica import criar_llm
from jarvis.brain.llm import LLMComFallback
from jarvis.config import PASTA_MODELOS, Config
from jarvis.core.activation import ComandoAtivacao, detectar_comando_ativacao
from jarvis.core.assistant import Assistente
from jarvis.core.db import Lembrete
from jarvis.core.economia import ModoEconomia
from jarvis.core.events import Barramento
from jarvis.core.hotkeys import Atalhos
from jarvis.core.metrics import Cronometro
from jarvis.core.servicos import Servicos, frase_do_lembrete
from jarvis.core.speaker import Falador
from jarvis.core.state import Ativacao, Estado, MaquinaEstados, TransicaoInvalida
from jarvis.safety.confirm import eh_confirmacao
from jarvis.skills.ditado import eh_fim_do_ditado, preparar_ditado

log = logging.getLogger(__name__)

# Áudio guardado antes do disparo do barge-in: o começo da sua frase.
_MS_ANTES_DO_BARGE_IN = 900
_BLOCOS_RECENTES = int(2.0 * TAXA / TAMANHO_BLOCO)  # ~2 s
DICA_CONFIRMACAO = "Sim. Não. Pode. Confirmo. Pode sim. Cancela. Não, obrigado."
# Tentativas seguidas sem fala (~6 s cada) antes de encerrar o ditado sozinho.
_DITADO_MAX_SILENCIOS = 5
# No jogo: tentativas seguidas sem resposta antes de parar de ouvir sozinho.
_JOGO_MAX_SILENCIOS = 2


class ModoVozIndisponivel(Exception):
    """Algo essencial (microfone, alto-falante) falhou; cair para o modo texto."""


@dataclass
class Componentes:
    microfone: Microfone
    reprodutor: Reprodutor
    vad_gravacao: Any
    vad_barge_in: Any
    stt: TranscritorWhisper
    tts: TTSComFallback
    wake: DetectorWakeWord | None
    llm: LLMComFallback


def criar_componentes(cfg: Config) -> Componentes:
    try:
        entrada = resolver_dispositivo(cfg.audio.microfone, "entrada")
        saida = resolver_dispositivo(cfg.audio.alto_falante, "saida")
    except DispositivoNaoEncontrado as erro:
        raise ModoVozIndisponivel(str(erro)) from erro

    wake = None
    if cfg.wake_word.ativo:
        try:
            modelo = criar_modelo_openwakeword(PASTA_MODELOS / "openwakeword", cfg.wake_word.modelo)
            wake = DetectorWakeWord(modelo, cfg.wake_word.limiar)
        except Exception as erro:
            # Sem wake word o Jarvis continua funcionando pelo atalho.
            log.warning("Wake word indisponível (%s); use o atalho", erro)

    return Componentes(
        microfone=Microfone(entrada),
        reprodutor=Reprodutor(saida),
        vad_gravacao=SileroVAD(),
        vad_barge_in=SileroVAD(),
        stt=criar_stt(cfg),
        tts=criar_tts(cfg),
        wake=wake,
        llm=criar_llm(cfg),
    )


def criar_stt(cfg: Config):
    """Whisper do PC, ou o do Groq com o do PC de reserva (`stt.motor: groq`)."""
    local = TranscritorWhisper(cfg.stt, PASTA_MODELOS, cfg.assistente.nome)
    if cfg.stt.motor != "groq":
        return local
    provedor = cfg.llm.provedores.get(cfg.stt.provedor_nuvem)
    if provedor is None:
        log.warning(
            "stt.provedor_nuvem '%s' não configurado; usando o Whisper do PC",
            cfg.stt.provedor_nuvem,
        )
        return local
    nuvem = TranscritorNuvem(
        base_url=provedor.base_url,
        chave=cfg.segredos.chave(provedor.chave_env),
        modelo=cfg.stt.modelo_nuvem,
        idioma=cfg.stt.idioma,
        prompt=montar_prompt(cfg.assistente.nome, cfg.stt.vocabulario),
        timeout_s=cfg.stt.timeout_nuvem_s,
    )
    return STTComFallback(nuvem, local)


def criar_tts(cfg: Config) -> TTSComFallback:
    """Kokoro (local) com edge-tts de reserva, ou edge-tts com Piper de reserva."""
    edge = SintetizadorEdge(cfg.tts)
    if cfg.tts.motor == "kokoro":
        return TTSComFallback(cfg.tts, SintetizadorKokoro(cfg.tts, PASTA_MODELOS), edge)
    return TTSComFallback(cfg.tts, edge, SintetizadorPiper(cfg.tts, PASTA_MODELOS))


@dataclass
class Pedido:
    origem: str  # "atalho", "wake" ou "barge"
    # Bloco a partir do qual o áudio já interessa (wake word: o que vem depois dela).
    desde: int | None = None
    audio_inicial: list[Bloco] = field(default_factory=list)


class SessaoVoz:
    def __init__(
        self,
        cfg: Config,
        comp: Componentes,
        benchmark: bool = False,
        servicos: Servicos | None = None,
        eventos: Barramento | None = None,
    ) -> None:
        self.cfg = cfg
        self.comp = comp
        self.benchmark = benchmark
        self.servicos = servicos
        self.maquina = MaquinaEstados()
        # Tudo o que acontece vai para o barramento (o HUD e a bandeja assinam).
        self.eventos = eventos or Barramento()
        self.maquina.ao_mudar(lambda e, a: self.eventos.publicar("estado", (str(e), str(a))))
        self.microfone = comp.microfone
        self.reprodutor = comp.reprodutor
        self.tts = comp.tts
        self.stt = comp.stt
        ollama = cfg.llm.provedores.get("ollama")
        self.economia = ModoEconomia(
            self.stt, self.tts, (ollama.base_url, ollama.modelo) if ollama else None
        )
        self.falador = Falador(comp.tts, comp.reprodutor)
        # Controle (lido pelas skills): não perturbe e ditado.
        self.nao_perturbe = cfg.nao_perturbe
        self.ditado = False
        self._ditado_vazios = 0
        self._jogo_silencios = 0
        self.assistente = Assistente(
            cfg,
            comp.llm,
            confirmar=self.confirmar_por_voz,
            servicos=servicos.para_skills(self) if servicos else {"controle": self},
        )
        if servicos is not None:
            servicos.agendador.ao_disparar = self.ao_disparar_lembrete
        b = cfg.barge_in
        self.portao = PortaoEco(b.margem_db, b.fala_minima_ms, b.limiar_vad, b.piso_rms)

        self._pedidos: asyncio.Queue[Pedido] = asyncio.Queue()
        self._pedido_pendente = False
        self._confirmando = False
        self._encerrar_gravacao = asyncio.Event()
        # True depois de um 'Jarvis, se desliga' confirmado: a sessão termina.
        self.encerrado = False
        self._recentes: deque[Bloco] = deque(maxlen=_BLOCOS_RECENTES)
        self._estava_falando = False
        self._tarefa_escuta: asyncio.Task[None] | None = None
        self._tarefas: set[asyncio.Task[Any]] = set()
        self._bipe = gerar_bipe(self.reprodutor.taxa)

    @property
    def trat(self) -> str:
        return self.cfg.assistente.tratamento

    # ================= estados =================

    def _ir(self, estado: Estado) -> None:
        try:
            self.maquina.mudar(estado)
        except TransicaoInvalida as erro:
            # Não derruba a sessão por isso, mas deixa rastro para corrigir.
            log.error("Transição inválida: %s", erro)
            self.maquina.estado = estado

    def _em_segundo_plano(self, coro: Any) -> None:
        tarefa = asyncio.create_task(coro)
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefas.discard)

    # ================= escuta contínua =================

    def _iniciar_escuta(self) -> None:
        self.microfone.abrir()
        if self._tarefa_escuta is None or self._tarefa_escuta.done():
            self._tarefa_escuta = asyncio.create_task(self._escutar())

    def _parar_escuta(self) -> None:
        if self._tarefa_escuta is not None:
            self._tarefa_escuta.cancel()
            self._tarefa_escuta = None
        self.microfone.fechar()

    async def _escutar(self) -> None:
        fila = self.microfone.assinar()
        try:
            while True:
                numero, bloco = await fila.get()
                self._recentes.append((numero, bloco))
                try:
                    self.analisar_bloco(numero, bloco)
                except Exception:
                    log.exception("Falha ao analisar o áudio")
        finally:
            self.microfone.cancelar(fila)

    def analisar_bloco(self, numero: int, bloco: np.ndarray) -> None:
        """Decide, bloco a bloco, se é hora de ouvir ou de parar de falar."""
        ativacao = self.maquina.ativacao
        if ativacao is Ativacao.DESLIGADO:
            return
        falando = self.falador.falando and self.maquina.estado is not Estado.OUVINDO

        if falando and not self._estava_falando:
            self.comp.vad_barge_in.reiniciar()
            self.portao.reiniciar()
        self._estava_falando = falando

        wake = self.comp.wake
        # Não perturbe desliga a wake word; o atalho continua funcionando.
        if wake is not None and not self.nao_perturbe:
            # Alimenta sempre (o modelo depende do histórico), mas só age quando faz sentido.
            nota = wake.alimentar(bloco)
            pode_agir = self.maquina.estado is Estado.OCIOSO or (
                falando and self.cfg.barge_in.palavra and ativacao is Ativacao.ATIVO
            )
            if wake.detectou(nota) and pode_agir and not self._confirmando:
                wake.reiniciar()
                log.info("Wake word detectada (nota %.2f)", nota)
                if falando:
                    self.falador.interromper()
                self.pedir(Pedido("wake", desde=numero))
                return

        if (
            falando
            and self.cfg.barge_in.vad
            and ativacao is Ativacao.ATIVO
            and not self._confirmando
        ):
            prob = self.comp.vad_barge_in.probabilidade(bloco)
            rms = float(np.sqrt(np.mean(bloco * bloco)))
            if self.portao.processar(prob, rms, self.reprodutor.energia_recente()):
                log.info("Barge-in: você falou por cima (ganho do eco %.3f)", self.portao.ganho_eco)
                self.falador.interromper()
                blocos = int(_MS_ANTES_DO_BARGE_IN / (TAMANHO_BLOCO / TAXA * 1000))
                self.pedir(Pedido("barge", audio_inicial=list(self._recentes)[-blocos:]))

    def pedir(self, pedido: Pedido) -> None:
        if self._pedido_pendente:
            return
        self._pedido_pendente = True
        self._pedidos.put_nowait(pedido)

    # ================= atalhos =================

    def ao_apertar_falar(self) -> None:
        if self.maquina.ativacao is not Ativacao.ATIVO:
            self._status(f"(descansando; {self.cfg.atalhos.ativacao.upper()} me reativa)")
            return
        if self.maquina.estado is Estado.OUVINDO:
            self._encerrar_gravacao.set()
            return
        if self.falador.falando:
            log.info("Fala interrompida pelo atalho")
            self.falador.interromper()
        self.pedir(Pedido("atalho"))

    def ao_apertar_ativacao(self) -> None:
        if self.maquina.ativacao is Ativacao.ATIVO:
            self._em_segundo_plano(self.dormir())
        else:
            self._em_segundo_plano(self.ativar())

    # ================= modos de ativação =================

    async def dormir(self) -> None:
        self.falador.interromper()
        self.maquina.mudar_ativacao(Ativacao.DORMINDO)
        frase = self.cfg.wake_word.frase
        self._status(f"(descansando, quase sem gastar o PC: diga '{frase}' ou aperte o atalho)")
        await self.falar_simples(
            f"Estarei descansando, {self.trat}. Para me chamar, é só dizer {frase}."
        )
        await self.economia.entrar()

    async def desligar_escuta(self) -> None:
        self.falador.interromper()
        await self.falar_simples(
            f"Escuta desligada, {self.trat}. Aperte control, alt, K para me chamar de volta."
        )
        self.maquina.mudar_ativacao(Ativacao.DESLIGADO)
        self._parar_escuta()
        await self.economia.entrar()
        atalho = self.cfg.atalhos.ativacao.upper()
        self._status(f"(escuta desligada: o microfone está fechado; {atalho} reativa)")

    async def ativar(self) -> None:
        if self.maquina.ativacao is Ativacao.ATIVO:
            return
        if self.maquina.ativacao is Ativacao.DESLIGADO:
            try:
                self._iniciar_escuta()
            except MicrofoneIndisponivel as erro:
                log.error("Não consegui reabrir o microfone: %s", erro)
                return
        self.maquina.mudar_ativacao(Ativacao.ATIVO)
        self._status("(ativo)")
        if self.economia.ativo:
            self.falador.tocar_efeito(self._bipe)  # retorno imediato enquanto recarrega
            await self.economia.sair()
        await self.falar_simples(f"De volta, {self.trat}.")

    # ================= partes do fluxo =================

    async def falar_simples(self, texto: str) -> None:
        _imprimir(f"{self.cfg.assistente.nome}: {texto}")
        self.eventos.publicar("resposta_fim", texto)
        self._ir(Estado.FALANDO)
        await self.falador.falar(texto)
        if self.maquina.estado is Estado.FALANDO:
            self._ir(Estado.OCIOSO)

    async def ouvir(self, pedido: Pedido | None = None, vocabulario: str | None = None) -> str:
        """Grava uma frase e devolve o texto ("" se não entendeu).

        `vocabulario`: palavras esperadas agora (ex.: sim/não), como dica para o Whisper.
        """
        pedido = pedido or Pedido("interno")
        self._pedido_pendente = False
        self._ir(Estado.OUVINDO)
        self._encerrar_gravacao.clear()
        if self.cfg.audio.bipe and pedido.origem not in ("barge", "ditado"):
            # Sem esperar o bipe acabar: depois da wake word você já pode estar
            # falando o comando ("Hey Jarvis, que horas são").
            self.falador.tocar_efeito(self._bipe)
        inicial = list(pedido.audio_inicial)
        if pedido.desde is not None:
            inicial = [(n, b) for n, b in self._recentes if n > pedido.desde]
        self._status("Ouvindo...")
        audio = await self.microfone.gravar_frase(
            self.comp.vad_gravacao, self.cfg.vad, self._encerrar_gravacao, inicial
        )
        self._ir(Estado.PENSANDO)
        if audio is None:
            return ""
        crono = Cronometro()
        # Num jogo, as palavras esperadas viram dica para o Whisper.
        texto = await self.stt.transcrever(
            audio, vocabulario or self.assistente.jogos.vocabulario()
        )
        crono.marcar("stt")
        duracao = audio.size / TAXA
        log.info("STT: %.1f s de áudio em %s", duracao, crono.resumo())
        if self.benchmark:
            _imprimir(f"  [tempos] fala={duracao:.1f}s stt={crono.marcas['stt']:.0f}ms")
        return texto

    async def encerrar_por_voz(self) -> None:
        """Fecha o Jarvis de vez, depois de um "sim" explícito.

        Diferente de "pode descansar" e "desliga a escuta": depois disto ele não
        ouve mais nada, nem o atalho; só volta abrindo o programa de novo.
        """
        pergunta = (
            f"Quer mesmo me fechar, {self.trat}? Depois disso eu só volto "
            "se o programa for aberto de novo."
        )
        if not await self.confirmar_por_voz(pergunta):
            await self.falar_simples(f"Tudo bem, {self.trat}. Continuo por aqui.")
            return
        await self.falar_simples(f"Até logo, {self.trat}.")
        log.info("Encerrado por voz")
        self.encerrado = True
        # No modo app, a interface fecha a bandeja e o HUD ao receber este evento.
        self.eventos.publicar("encerrar")

    async def confirmar_por_voz(self, pergunta: str) -> bool:
        """Pergunta em voz alta e só aceita um "sim" explícito."""
        self._confirmando = True
        try:
            # Roda no meio de uma resposta (dentro de uma tool): toca a pergunta
            # depois do que já está na fila, sem usar o falar_stream.
            await self.reprodutor.aguardar()
            _imprimir(f"\n{self.cfg.assistente.nome}: {pergunta}")
            self.reprodutor.enfileirar(await self.tts.sintetizar(pergunta))
            await self.reprodutor.aguardar()
            # Sem a dica, um "Sim." curto virava "Sengue." em 3 de 3 vozes testadas.
            resposta = await self.ouvir(vocabulario=DICA_CONFIRMACAO)
            _imprimir(f"Você: {resposta or '(nada)'}")
            return eh_confirmacao(resposta)
        finally:
            self._confirmando = False

    async def responder(self, texto: str) -> None:
        crono = Cronometro()
        _imprimir(f"{self.cfg.assistente.nome}: ", end="", flush=True)
        self.eventos.publicar("resposta_inicio")

        def mostrar(pedaco: str) -> None:
            _imprimir(pedaco, end="", flush=True)
            self.eventos.publicar("resposta_parcial", pedaco)

        def primeiro_audio() -> None:
            crono.marcar("primeiro_audio")
            self._ir(Estado.FALANDO)

        await self.falador.falar_stream(
            self.assistente.responder(texto),
            ao_texto=mostrar,
            ao_primeiro_audio=primeiro_audio,
        )
        _imprimir()
        self.eventos.publicar("resposta_fim", self.assistente.ultima_resposta)
        self.eventos.publicar("jogo", self.assistente.jogos.desenho())
        crono.marcar("total")
        if self.maquina.estado is not Estado.OUVINDO:
            self._ir(Estado.OCIOSO)
        if self.benchmark:
            llm = self.assistente.ultimo_cronometro
            _imprimir(f"  [tempos] {llm.resumo() if llm else ''} | voz: {crono.resumo()}")

    async def atender(self, pedido: Pedido) -> None:
        """Um ciclo completo: ouvir → decidir → responder."""
        if self.maquina.ativacao is Ativacao.DESLIGADO:
            self._pedido_pendente = False
            return
        if self.ditado and self.maquina.ativacao is Ativacao.ATIVO:
            await self._passo_do_ditado(pedido)
            return
        if self.maquina.ativacao is Ativacao.DORMINDO:
            # Descansando, "Hey Jarvis" (ou o atalho) já acorda: nem grava nem transcreve.
            # Antes era preciso dizer também "acorda", e o log mostrou 4 tentativas
            # para conseguir (a frase saía cortada ou depois da hora).
            self._pedido_pendente = False
            await self.ativar()
            return
        texto = await self.ouvir(pedido)
        comando = detectar_comando_ativacao(texto, self.cfg.assistente.chamadas)

        jogando = self.assistente.jogos.ativo is not None
        if not texto and jogando and pedido.origem == "jogo":
            # Silêncio no meio do jogo: tenta de novo uma vez, depois espera
            # o usuário chamar (o jogo continua ativo, só para de ouvir sozinho).
            self._jogo_silencios += 1
            if self._jogo_silencios >= _JOGO_MAX_SILENCIOS:
                self._jogo_silencios = 0
                self._ir(Estado.OCIOSO)
                await self.falar_simples(
                    f"Vou esperar, {self.trat}. Diga {self.cfg.wake_word.frase} "
                    "quando quiser continuar o jogo."
                )
            else:
                self._ir(Estado.OCIOSO)
                self.pedir(Pedido("jogo"))
            return
        if not texto:
            self._status("(não entendi)")
            await self.falar_simples(f"Não entendi, {self.trat}. Pode repetir?")
            return
        self._jogo_silencios = 0
        _imprimir(f"Você: {texto}")
        self.eventos.publicar("usuario", texto)
        if comando is ComandoAtivacao.DORMIR:
            await self.dormir()
        elif comando is ComandoAtivacao.DESLIGAR_ESCUTA:
            await self.desligar_escuta()
        elif comando is ComandoAtivacao.ACORDAR:
            await self.falar_simples(f"Já estou aqui, {self.trat}.")
        elif comando is ComandoAtivacao.ENCERRAR:
            await self.encerrar_por_voz()
        else:
            await self.responder(texto)
            if self.ditado:
                # A resposta ligou o ditado: já começa a ouvir a primeira frase.
                self._ditado_vazios = 0
                self.pedir(Pedido("ditado"))
            elif self.assistente.jogos.ativo is not None:
                # No jogo, a vez é sua: já ouve a jogada, sem precisar da wake word.
                self.pedir(Pedido("jogo"))

    # ================= eventos =================

    def _status(self, texto: str) -> None:
        _imprimir(f"  {texto}", flush=True)
        self.eventos.publicar("status", texto)

    # ================= controle (usado pelas skills) =================

    def definir_nao_perturbe(self, ativo: bool) -> None:
        self.nao_perturbe = ativo
        self.eventos.publicar("nao_perturbe", ativo)
        self._status(
            "(não perturbe ligado: sem wake word e sem falas por conta própria)"
            if ativo
            else "(não perturbe desligado)"
        )

    def iniciar_ditado(self) -> bool:
        self.ditado = True
        return True

    async def _passo_do_ditado(self, pedido: Pedido) -> None:
        """No ditado, cada frase ouvida é digitada na janela em foco."""
        texto = await self.ouvir(pedido)
        if not texto:
            self._ir(Estado.OCIOSO)
            self._ditado_vazios += 1
            if self._ditado_vazios >= _DITADO_MAX_SILENCIOS:
                self.ditado = False
                await self.falar_simples(f"Encerrei o ditado por falta de fala, {self.trat}.")
            else:
                self.pedir(Pedido("ditado"))
            return
        self._ditado_vazios = 0
        if eh_fim_do_ditado(texto):
            self.ditado = False
            self._ir(Estado.OCIOSO)
            await self.falar_simples(f"Ditado encerrado, {self.trat}.")
            return
        _imprimir(f"  [ditado] {texto}")
        try:
            await asyncio.to_thread(winapi.digitar, preparar_ditado(texto))
        except OSError as erro:
            log.error("Ditado: %s", erro)
            self.ditado = False
            self._ir(Estado.OCIOSO)
            await self.falar_simples(f"Não consegui digitar nessa janela, {self.trat}.")
            return
        self._ir(Estado.OCIOSO)
        self.pedir(Pedido("ditado"))

    # ================= lembretes =================

    async def ao_disparar_lembrete(self, lembrete: Lembrete, atrasado: bool) -> None:
        frase = frase_do_lembrete(lembrete, atrasado, self.trat)
        await asyncio.to_thread(winapi.notificar, self.cfg.assistente.nome, frase)
        if self.nao_perturbe or self.maquina.ativacao is not Ativacao.ATIVO:
            log.info("Lembrete %s só como notificação (não perturbe)", lembrete.id)
            return
        # Não atropela uma conversa: espera ficar ocioso (até 2 minutos).
        for _ in range(240):
            if self.maquina.estado is Estado.OCIOSO and not self.falador.falando:
                break
            await asyncio.sleep(0.5)
        await self.falar_simples(frase)

    # ================= ciclo principal =================

    async def preparar(self) -> None:
        try:
            self.microfone.testar()
            self.reprodutor.iniciar()
        except MicrofoneIndisponivel as erro:
            raise ModoVozIndisponivel(f"Microfone indisponível: {erro}") from erro
        except Exception as erro:
            raise ModoVozIndisponivel(f"Alto-falante indisponível: {erro}") from erro
        if not self.stt.carregado:
            self._status("Carregando o reconhecimento de voz (na primeira vez baixa ~480 MB)...")
        await self.stt.carregar_async()
        # Primeira chamada do scipy custa ~150 ms (filtros e cache); paga agora.
        aplicar_efeito(self._bipe, self.reprodutor.taxa, self.cfg.tts.efeito)
        # Carrega o modelo de voz (Kokoro) agora, e não na primeira frase.
        with contextlib.suppress(Exception):
            await self.tts.sintetizar("Pronto.")
        if not self.tts.principal.disponivel() or not self.tts.reserva.disponivel():
            # Modelos de voz que faltarem são baixados em segundo plano; enquanto
            # isso, a outra voz assume.
            self._em_segundo_plano(self._baixar_voz_offline())

    async def executar(self) -> None:
        atalhos = Atalhos(asyncio.get_running_loop())
        try:
            await self.preparar()
            atalhos.registrar(self.cfg.atalhos.falar, self.ao_apertar_falar)
            atalhos.registrar(self.cfg.atalhos.ativacao, self.ao_apertar_ativacao)
            atalhos.registrar(self.cfg.atalhos.hud, lambda: self.eventos.publicar("hud_alternar"))
            atalhos.iniciar()
            self._iniciar_escuta()
            loop = asyncio.get_running_loop()

            def agente_terminou(jogo, resultado, erro) -> None:
                # Roda na thread do agente: a fala é agendada no loop da voz.
                frase = frase_de_fim(jogo, resultado, erro, self.trat)
                loop.call_soon_threadsafe(self._em_segundo_plano, self.falar_simples(frase))

            self.assistente.ctx.agente.ao_terminar = agente_terminou
            if self.servicos is not None:
                self._em_segundo_plano(self.servicos.agendador.executar())

            falar = self.cfg.atalhos.falar.upper()
            _imprimir("\nModo voz ativo.")
            if self.comp.wake is not None:
                _imprimir(f"  Diga '{self.cfg.wake_word.frase}' ou aperte {falar} e fale.")
            else:
                _imprimir(f"  Aperte {falar} e fale (wake word indisponível; veja o log).")
            _imprimir(f"  {self.cfg.atalhos.ativacao.upper()}: descansar / reativar.")
            _imprimir("  Ctrl+C neste terminal encerra.\n")
            await self.falar_simples(f"Às suas ordens, {self.trat}.")

            while not self.encerrado:
                pedido = await self._pedidos.get()
                try:
                    await self.atender(pedido)
                except Exception:
                    log.exception("Falha ao atender o pedido")
                    self._pedido_pendente = False
                    self.maquina.estado = Estado.OCIOSO
                    with contextlib.suppress(Exception):
                        await self.falar_simples(f"Desculpe, {self.trat}, algo deu errado.")
        finally:
            self.assistente.ctx.agente.parar("assistente encerrado")
            atalhos.remover_todos()
            self.falador.interromper()
            self._parar_escuta()
            for tarefa in list(self._tarefas):
                tarefa.cancel()
            self.reprodutor.fechar()

    async def _baixar_voz_offline(self) -> None:
        try:
            if self.cfg.tts.motor == "kokoro":
                await asyncio.to_thread(baixar_kokoro, PASTA_MODELOS)
                log.info("Modelo do Kokoro baixado")
            else:
                await asyncio.to_thread(baixar_voz_piper, self.cfg.tts.voz_offline, PASTA_MODELOS)
                log.info("Voz offline baixada: %s", self.cfg.tts.voz_offline)
        except Exception as erro:
            log.warning("Não consegui baixar a voz offline: %s", type(erro).__name__)


async def testar_wake_word(cfg: Config, segundos: float = 60.0) -> None:
    """Mostra a nota da wake word ao vivo, para calibrar o limiar com a sua voz."""
    entrada = resolver_dispositivo(cfg.audio.microfone, "entrada")
    modelo = criar_modelo_openwakeword(PASTA_MODELOS / "openwakeword", cfg.wake_word.modelo)
    detector = DetectorWakeWord(modelo, cfg.wake_word.limiar)
    microfone = Microfone(entrada)
    microfone.abrir()
    fila = microfone.assinar()
    print(f"Diga '{cfg.wake_word.frase}' algumas vezes (limiar atual: {cfg.wake_word.limiar}).")
    print(f"Mostrando por {segundos:.0f} s. Ctrl+C encerra.\n")
    maior = 0.0
    fim = asyncio.get_running_loop().time() + segundos
    try:
        while asyncio.get_running_loop().time() < fim:
            _, bloco = await fila.get()
            nota = detector.alimentar(bloco)
            if nota >= 0.05:
                maior = max(maior, nota)
                barra = "#" * int(nota * 40)
                marca = "  <-- ATIVARIA" if detector.detectou(nota) else ""
                print(f"  {nota:4.2f} {barra}{marca}")
    finally:
        microfone.fechar()
    print(f"\nMaior nota: {maior:.2f}. Se nunca passou do limiar, diminua wake_word.limiar.")


def _status(texto: str) -> None:
    _imprimir(f"  {texto}", flush=True)


def _imprimir(*args, **kwargs) -> None:
    # No modo --app (pythonw) não há console: sys.stdout pode ser None.
    if sys.stdout is not None:
        print(*args, **kwargs)
