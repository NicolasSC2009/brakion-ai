"""Modo voz (F2): push-to-talk → grava → transcreve → responde falando.

Fluxo de uma interação:

    Ctrl+Alt+J ─► bipe ─► grava até o silêncio (VAD) ─► Whisper (CPU)
        ─► Assistente (atalho local ou LLM + tools) ─► Falador (TTS por frase)

Apertar o atalho de novo enquanto ele fala interrompe a fala e já começa a
ouvir. Apertar enquanto ele ouve encerra a gravação na hora.
"""

from __future__ import annotations

import asyncio
import logging
import sys

from jarvis.audio.capture import Microfone, MicrofoneIndisponivel
from jarvis.audio.devices import DispositivoNaoEncontrado, resolver_dispositivo
from jarvis.audio.effects import aplicar_efeito, gerar_bipe
from jarvis.audio.playback import Reprodutor
from jarvis.audio.stt import TranscritorWhisper
from jarvis.audio.tts import (
    SintetizadorEdge,
    SintetizadorPiper,
    TTSComFallback,
    baixar_voz_piper,
)
from jarvis.audio.vad import SileroVAD
from jarvis.brain.fabrica import criar_llm
from jarvis.config import PASTA_MODELOS, Config
from jarvis.core.assistant import Assistente
from jarvis.core.hotkeys import Atalhos
from jarvis.core.metrics import Cronometro
from jarvis.core.speaker import Falador
from jarvis.core.state import Estado
from jarvis.safety.confirm import eh_confirmacao

log = logging.getLogger(__name__)


class ModoVozIndisponivel(Exception):
    """Algo essencial (microfone, alto-falante) falhou; cair para o modo texto."""


class SessaoVoz:
    def __init__(self, cfg: Config, benchmark: bool = False) -> None:
        self.cfg = cfg
        self.benchmark = benchmark
        self.estado = Estado.OCIOSO
        self._pedido = asyncio.Event()
        self._encerrar_gravacao = asyncio.Event()

        try:
            entrada = resolver_dispositivo(cfg.audio.microfone, "entrada")
            saida = resolver_dispositivo(cfg.audio.alto_falante, "saida")
        except DispositivoNaoEncontrado as erro:
            raise ModoVozIndisponivel(str(erro)) from erro

        self.microfone = Microfone(entrada)
        self.reprodutor = Reprodutor(saida)
        self.vad = SileroVAD()
        self.stt = TranscritorWhisper(cfg.stt, PASTA_MODELOS)
        self.tts = TTSComFallback(
            cfg.tts, SintetizadorEdge(cfg.tts), SintetizadorPiper(cfg.tts, PASTA_MODELOS)
        )
        self.falador = Falador(self.tts, self.reprodutor)
        self.assistente = Assistente(cfg, criar_llm(cfg), confirmar=self.confirmar_por_voz)
        self._bipe = gerar_bipe(self.reprodutor.taxa)

    # ---------- atalho ----------

    def ao_apertar_atalho(self) -> None:
        if self.estado is Estado.OUVINDO:
            self._encerrar_gravacao.set()
            return
        if self.falador.falando:
            log.info("Fala interrompida pelo atalho")
            self.falador.interromper()
        self._pedido.set()

    # ---------- partes do fluxo ----------

    async def ouvir(self) -> str:
        """Bipe, grava uma frase e devolve o texto ("" se não entendeu)."""
        self.estado = Estado.OUVINDO
        self._encerrar_gravacao.clear()
        if self.cfg.audio.bipe:
            self.falador.tocar_efeito(self._bipe)
            await self.reprodutor.aguardar()  # o bipe não pode vazar para a gravação
        _status("Ouvindo...")
        audio = await self.microfone.gravar_frase(self.vad, self.cfg.vad, self._encerrar_gravacao)
        self.estado = Estado.PENSANDO
        if audio is None:
            return ""
        crono = Cronometro()
        texto = await self.stt.transcrever(audio)
        crono.marcar("stt")
        duracao = audio.size / 16_000
        log.info("STT: %.1f s de áudio em %s", duracao, crono.resumo())
        if self.benchmark:
            print(f"  [tempos] fala={duracao:.1f}s stt={crono.marcas['stt']:.0f}ms")
        return texto

    async def confirmar_por_voz(self, pergunta: str) -> bool:
        """Pergunta em voz alta e só aceita um "sim" explícito."""
        # Roda no meio de uma resposta (dentro de uma tool), então não usa o
        # falar_stream: toca a pergunta direto depois do que já está na fila.
        await self.reprodutor.aguardar()
        print(f"\n{self.cfg.assistente.nome}: {pergunta}")
        self.reprodutor.enfileirar(await self.tts.sintetizar(pergunta))
        await self.reprodutor.aguardar()
        resposta = await self.ouvir()
        print(f"Você: {resposta or '(nada)'}")
        return eh_confirmacao(resposta)

    async def responder(self, texto: str) -> None:
        crono = Cronometro()
        nome = self.cfg.assistente.nome
        print(f"{nome}: ", end="", flush=True)
        self.estado = Estado.FALANDO
        await self.falador.falar_stream(
            self.assistente.responder(texto),
            ao_texto=lambda pedaco: print(pedaco, end="", flush=True),
            ao_primeiro_audio=lambda: crono.marcar("primeiro_audio"),
        )
        print()
        crono.marcar("total")
        self.estado = Estado.OCIOSO
        if self.benchmark:
            llm = self.assistente.ultimo_cronometro
            print(f"  [tempos] {llm.resumo() if llm else ''} | voz: {crono.resumo()}")

    # ---------- ciclo principal ----------

    async def executar(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            self.microfone.testar()
            self.reprodutor.iniciar()
        except MicrofoneIndisponivel as erro:
            raise ModoVozIndisponivel(f"Microfone indisponível: {erro}") from erro
        except Exception as erro:
            raise ModoVozIndisponivel(f"Alto-falante indisponível: {erro}") from erro

        atalhos = Atalhos(loop)
        try:
            if not self.stt.carregado:
                _status("Carregando o reconhecimento de voz (na primeira vez baixa ~480 MB)...")
            await self.stt.carregar_async()
            # Primeira chamada do scipy custa ~150 ms (filtros e cache); paga agora.
            aplicar_efeito(self._bipe, self.reprodutor.taxa, self.cfg.tts.efeito)
            if not self.tts.offline.disponivel():
                # A voz offline só é usada sem internet; baixa em segundo plano.
                self._baixando = asyncio.create_task(self._baixar_voz_offline())
            atalhos.registrar(self.cfg.atalhos.falar, self.ao_apertar_atalho)

            trat = self.cfg.assistente.tratamento
            print(f"\nModo voz ativo. Aperte {self.cfg.atalhos.falar.upper()} e fale.")
            print("Ctrl+C neste terminal encerra.\n")
            await self.falador.falar(f"Às suas ordens, {trat}.")

            while True:
                await self._pedido.wait()
                self._pedido.clear()
                texto = await self.ouvir()
                if not texto:
                    _status("(não entendi)")
                    await self.falador.falar(f"Não entendi, {trat}. Pode repetir?")
                    continue
                print(f"Você: {texto}")
                await self.responder(texto)
        finally:
            atalhos.remover_todos()
            self.falador.interromper()
            self.reprodutor.fechar()

    async def _baixar_voz_offline(self) -> None:
        try:
            await asyncio.to_thread(baixar_voz_piper, self.cfg.tts.voz_offline, PASTA_MODELOS)
            log.info("Voz offline baixada: %s", self.cfg.tts.voz_offline)
        except Exception as erro:
            log.warning("Não consegui baixar a voz offline: %s", type(erro).__name__)


def _status(texto: str) -> None:
    print(f"  {texto}", file=sys.stdout, flush=True)
