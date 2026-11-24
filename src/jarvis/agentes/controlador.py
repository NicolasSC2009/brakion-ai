"""Liga os agentes ao Jarvis: inicia numa thread, para por voz e avisa o resultado.

O agente roda numa thread própria (laço apertado a 60 fps), separado do loop
asyncio da voz: assim "Hey Jarvis, para" continua funcionando enquanto ele joga.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from jarvis.agentes import allowlist
from jarvis.agentes.base_agent import AgenteDeJogo, Resultado

log = logging.getLogger(__name__)


def _criar_agente(jogo: str, debug: bool) -> AgenteDeJogo:
    if jogo == "dino":
        from jarvis.agentes.dino import AgenteDino

        return AgenteDino(debug=debug)
    raise allowlist.JogoNaoPermitido(jogo)


class ControladorAgente:
    def __init__(self, fabrica: Callable[[str, bool], AgenteDeJogo] = _criar_agente) -> None:
        self._fabrica = fabrica
        self._agente: AgenteDeJogo | None = None
        self._thread: threading.Thread | None = None
        # Chamado (na thread do agente) quando a partida termina.
        self.ao_terminar: Callable[[str, Resultado | None, str | None], None] | None = None

    @property
    def rodando(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def iniciar(self, jogo: str, debug: bool = False) -> allowlist.JogoPermitido:
        """Começa a jogar em segundo plano. Recusa jogos fora da allowlist."""
        permitido = allowlist.verificar(jogo)
        if self.rodando:
            raise RuntimeError("Já estou jogando. Diga 'para' ou aperte F12 antes.")
        self._agente = self._fabrica(jogo, debug)
        self._thread = threading.Thread(
            target=self._rodar, args=(jogo, self._agente), daemon=True, name=f"agente-{jogo}"
        )
        self._thread.start()
        return permitido

    def parar(self, motivo: str = "pedido por voz") -> bool:
        if self._agente is None or not self.rodando:
            return False
        self._agente.parar(motivo)
        return True

    def _rodar(self, jogo: str, agente: AgenteDeJogo) -> None:
        resultado: Resultado | None = None
        erro: str | None = None
        try:
            resultado = agente.executar()
            log.info("Agente %s terminou: %s", jogo, resultado)
        except Exception as e:  # preparar() falhou: jogo não abriu, não calibrou...
            log.exception("Agente %s não conseguiu jogar", jogo)
            erro = str(e)
        if self.ao_terminar is not None:
            try:
                self.ao_terminar(jogo, resultado, erro)
            except Exception:
                log.exception("Aviso de fim do agente falhou")


def frase_de_fim(jogo: str, resultado: Resultado | None, erro: str | None, tratamento: str) -> str:
    nome = allowlist.JOGOS_PERMITIDOS[jogo].nome if jogo in allowlist.JOGOS_PERMITIDOS else jogo
    if erro is not None:
        return f"Não consegui jogar o {nome}, {tratamento}. {erro}"
    assert resultado is not None
    segundos = round(resultado.segundos)
    motivos = {
        "fim de jogo": f"Perdi no {nome} depois de {segundos} segundos",
        "tecla de pânico": "Parei de jogar, como pedido pela tecla de pânico",
        "mouse no canto (failsafe)": "Parei de jogar: o mouse foi para o canto da tela",
        "pedido por voz": "Parei de jogar",
    }
    return f"{motivos.get(resultado.motivo, f'Parei de jogar ({resultado.motivo})')}, {tratamento}."
