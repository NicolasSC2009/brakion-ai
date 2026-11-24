"""Base dos agentes: capturar → processar → decidir → agir, com freios de emergência.

Freios (qualquer um para na hora e solta todas as teclas):
1. tecla de pânico (F12): lida com GetAsyncKeyState a cada quadro E por uma
   thread "vigia" a cada 10 ms. O vigia garante a parada mesmo se o laço
   principal travar (ex.: captura de tela lenta);
2. failsafe do mouse: cursor no canto superior esquerdo da tela;
3. `parar()` chamado de fora (ex.: "Hey Jarvis, para").

Por que não um hook de teclado: o F12 é reservado ao depurador no
RegisterHotKey, e um hook global é mais pesado e mais "suspeito" para
antivírus. Ler o estado da tecla é simples e não depende de foco.
"""

from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from jarvis import winapi

log = logging.getLogger(__name__)

CANTO_FAILSAFE = 5  # px a partir do canto superior esquerdo


class Teclado:
    """Aperta/solta teclas e lembra quais estão apertadas, para soltar tudo no fim."""

    def __init__(
        self,
        baixo: Callable[[int], None] = winapi.tecla_baixo,
        cima: Callable[[int], None] = winapi.tecla_cima,
    ) -> None:
        self._baixo = baixo
        self._cima = cima
        self._apertadas: set[int] = set()
        self._trava = threading.Lock()

    def apertar(self, vk: int) -> None:
        with self._trava:
            if vk not in self._apertadas:
                self._baixo(vk)
                self._apertadas.add(vk)

    def soltar(self, vk: int) -> None:
        with self._trava:
            if vk in self._apertadas:
                self._cima(vk)
                self._apertadas.discard(vk)

    def soltar_todas(self) -> None:
        with self._trava:
            for vk in list(self._apertadas):
                try:
                    self._cima(vk)
                except OSError:
                    log.exception("Falha ao soltar a tecla %s", vk)
            self._apertadas.clear()

    @property
    def apertadas(self) -> set[int]:
        with self._trava:
            return set(self._apertadas)


@dataclass
class Freios:
    """De onde vêm os sinais de parada (injetável nos testes)."""

    tecla_panico: int = winapi.VK_F12
    tecla_pressionada: Callable[[int], bool] = winapi.tecla_esta_pressionada
    cursor: Callable[[], tuple[int, int]] = winapi.posicao_cursor

    def motivo(self) -> str | None:
        if self.tecla_pressionada(self.tecla_panico):
            return "tecla de pânico"
        x, y = self.cursor()
        if x <= CANTO_FAILSAFE and y <= CANTO_FAILSAFE:
            return "mouse no canto (failsafe)"
        return None


@dataclass
class Resultado:
    motivo: str
    segundos: float
    quadros: int
    fps_medio: float


class AgenteDeJogo(ABC):
    nome = "agente"

    def __init__(
        self,
        teclado: Teclado | None = None,
        freios: Freios | None = None,
        fps: float = 60.0,
        debug: bool = False,
    ) -> None:
        self.teclado = teclado or Teclado()
        self.freios = freios or Freios()
        self.fps = fps
        self.debug = debug
        self._parar = threading.Event()
        self.motivo_parada: str | None = None

    # ---- para as subclasses ----

    @abstractmethod
    def preparar(self) -> None:
        """Abre o jogo, calibra a região etc. (antes do laço)."""

    @abstractmethod
    def capturar(self) -> np.ndarray:
        """Imagem da região do jogo (cinza, uint8)."""

    @abstractmethod
    def passo(self, quadro: np.ndarray, agora: float) -> str | None:
        """Decide e age. Devolve um motivo para encerrar (ex.: 'fim de jogo') ou None."""

    def mostrar_debug(self, quadro: np.ndarray) -> None:  # noqa: B027 - opcional
        """Janela com a visão do agente (só quando debug=True)."""

    # ---- controle ----

    def parar(self, motivo: str = "pedido de parada") -> None:
        if not self._parar.is_set():
            self.motivo_parada = motivo
            self._parar.set()
        # Soltar aqui mesmo (e não só no fim do laço) é o que faz a parada ser imediata.
        self.teclado.soltar_todas()

    @property
    def rodando(self) -> bool:
        return not self._parar.is_set()

    def _vigiar(self) -> None:
        while not self._parar.is_set():
            motivo = self.freios.motivo()
            if motivo is not None:
                log.warning("Agente parado: %s", motivo)
                self.parar(motivo)
                return
            time.sleep(0.01)

    def executar(self, duracao_max_s: float | None = None) -> Resultado:
        self.preparar()
        vigia = threading.Thread(target=self._vigiar, daemon=True, name="vigia-agente")
        vigia.start()
        inicio = time.perf_counter()
        quadros = 0
        intervalo = 1.0 / self.fps
        try:
            while not self._parar.is_set():
                comeco = time.perf_counter()
                if (motivo := self.freios.motivo()) is not None:
                    self.parar(motivo)
                    break
                if duracao_max_s is not None and comeco - inicio > duracao_max_s:
                    self.parar("tempo máximo")
                    break
                quadro = self.capturar()
                fim = self.passo(quadro, comeco - inicio)
                quadros += 1
                if self.debug:
                    self.mostrar_debug(quadro)
                if fim is not None:
                    self.parar(fim)
                    break
                sobra = intervalo - (time.perf_counter() - comeco)
                if sobra > 0:
                    time.sleep(sobra)
        except Exception:
            log.exception("Agente %s falhou", self.nome)
            self.parar("erro")
        finally:
            self.teclado.soltar_todas()
            self._parar.set()
        segundos = time.perf_counter() - inicio
        return Resultado(
            motivo=self.motivo_parada or "fim",
            segundos=segundos,
            quadros=quadros,
            fps_medio=quadros / segundos if segundos > 0 else 0.0,
        )
