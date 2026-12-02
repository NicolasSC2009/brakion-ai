"""Modo `--app`: bandeja + HUD, sem terminal. É o que o atalho do Windows abre.

Threads:
- principal: Qt (HUD, bandeja). O Qt exige a thread principal.
- "voz": um loop asyncio próprio com a SessaoVoz (microfone, wake word, LLM...).

As duas conversam só por:
- eventos (voz → interface), pelo Barramento + Ponte (sinal Qt);
- comandos (interface → voz), com `loop.call_soon_threadsafe`.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import sys
import threading
from collections.abc import Callable
from typing import Any

from jarvis.config import RAIZ_PROJETO, Config
from jarvis.core import autostart
from jarvis.core.events import Barramento

log = logging.getLogger(__name__)

_NOME_MUTEX = "Local\\JarvisAssistentePessoal"
ERROR_ALREADY_EXISTS = 183


def ja_esta_rodando() -> bool:
    """Mutex com nome: se já existe, outra instância do Jarvis está aberta."""
    ctypes.windll.kernel32.CreateMutexW(None, False, _NOME_MUTEX)
    return ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS


class ExecutorVoz:
    """Roda a SessaoVoz numa thread com o próprio loop asyncio."""

    def __init__(self, cfg: Config, eventos: Barramento) -> None:
        self.cfg = cfg
        self.eventos = eventos
        self.sessao: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tarefa: asyncio.Task[None] | None = None
        self._parando = threading.Event()
        self._thread = threading.Thread(target=self._rodar, name="voz", daemon=True)

    def iniciar(self) -> None:
        self._thread.start()

    def _rodar(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._principal())
        finally:
            self._loop.close()

    async def _principal(self) -> None:
        from jarvis.core.servicos import criar_servicos
        from jarvis.core.voice_loop import ModoVozIndisponivel, SessaoVoz, criar_componentes
        from jarvis.skills.registry import descobrir_skills

        # Antes de carregar os modelos: assim dá para desligar no meio do carregamento.
        self._tarefa = asyncio.current_task()
        if self._parando.is_set():
            return
        descobrir_skills()
        self.eventos.publicar("estado", ("carregando", "ativo"))
        try:
            componentes = await asyncio.to_thread(criar_componentes, self.cfg)
            self.sessao = SessaoVoz(
                self.cfg, componentes, servicos=criar_servicos(self.cfg), eventos=self.eventos
            )
            await self.sessao.executar()
        except ModoVozIndisponivel as erro:
            log.error("Modo voz indisponível: %s", erro)
            self.eventos.publicar("erro", f"Não consegui usar o áudio: {erro}")
        except asyncio.CancelledError:
            log.info("Sessão de voz encerrada")
        except Exception as erro:
            log.exception("A sessão de voz caiu")
            self.eventos.publicar("erro", f"Algo deu errado: {type(erro).__name__}. Veja os logs.")

    def chamar(self, funcao: Callable[..., Any], *args: Any) -> None:
        """Executa `funcao(*args)` na thread da voz (se ela já estiver pronta)."""
        if self._loop is not None and self.sessao is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(funcao, *args)

    def parar(self, espera_s: float = 5.0) -> bool:
        """Encerra a sessão; True só se a thread terminou mesmo (microfone fechado)."""
        self._parando.set()
        if self.sessao is not None:
            # A fala em andamento pode absorver o cancelamento: o laço confere isto.
            self.sessao.encerrado = True
        if self._loop is not None and self._tarefa is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._tarefa.cancel)
        self._thread.join(timeout=espera_s)
        return not self._thread.is_alive()


def _sem_console() -> None:
    """Com pythonw não existe console: sys.stdout/stderr são None e qualquer print quebraria."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


def executar_app(cfg: Config) -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox

    from jarvis.ui.hud import Hud
    from jarvis.ui.ponte import Ponte
    from jarvis.ui.tray import AcoesBandeja, Bandeja

    _sem_console()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # fechar o HUD não fecha o Jarvis

    if ja_esta_rodando():
        QMessageBox.information(
            None,
            cfg.assistente.nome,
            f"O {cfg.assistente.nome} já está aberto (veja o ícone na bandeja).",
        )
        return 0

    eventos = Barramento()
    ponte = Ponte(eventos)
    hud = Hud(cfg.assistente.nome)
    voz = ExecutorVoz(cfg, eventos)

    def sair() -> None:
        hud.hide()
        bandeja.hide()
        voz.parar()
        app.quit()

    def alternar_iniciar_com_windows(ativo: bool) -> None:
        if ativo:
            autostart.ativar()
        else:
            autostart.desativar()

    acoes = AcoesBandeja(
        alternar_ativacao=lambda: voz.chamar(voz.sessao.ao_apertar_ativacao),
        definir_nao_perturbe=lambda ativo: voz.chamar(voz.sessao.definir_nao_perturbe, ativo),
        mostrar_hud=hud.setVisible,
        abrir_logs=lambda: os.startfile(RAIZ_PROJETO / cfg.log.pasta),  # type: ignore[attr-defined]
        abrir_config=lambda: os.startfile(RAIZ_PROJETO / "config.yaml"),  # type: ignore[attr-defined]
        iniciar_com_windows=alternar_iniciar_com_windows,
        inicia_com_windows=autostart.esta_ativo,
        sair=sair,
    )
    bandeja = Bandeja(acoes, cfg.assistente.nome)
    ponte.evento.connect(hud.ao_evento)
    ponte.evento.connect(bandeja.ao_evento)
    # "Jarvis, se desliga" (confirmado por voz) fecha tudo, igual ao Sair da bandeja.
    ponte.evento.connect(lambda tipo, _dados: sair() if tipo == "encerrar" else None)

    bandeja.show()
    hud.show()
    voz.iniciar()
    log.info("Jarvis aberto no modo app (bandeja + HUD)")
    codigo = app.exec()
    ponte.desligar()
    return codigo
