"""Jogos em que o agente PODE jogar. Fora desta lista, ele se recusa a iniciar.

Critério para entrar: jogo simples, offline, sem placar online, sem
multiplayer, sem anti-cheat e sem termos de uso que proíbam automação.
Nunca adicione aqui jogos online ou competitivos.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class JogoPermitido:
    nome: str
    descricao: str
    # Endereço aberto no Chrome para jogar.
    endereco: str


JOGOS_PERMITIDOS: dict[str, JogoPermitido] = {
    "dino": JogoPermitido(
        nome="Dino do Chrome",
        descricao="O jogo do dinossauro do Chrome, offline (chrome://dino).",
        endereco="chrome://dino",
    ),
}


class JogoNaoPermitido(Exception):
    pass


def verificar(jogo: str) -> JogoPermitido:
    """Devolve o jogo se estiver na allowlist; senão, levanta JogoNaoPermitido."""
    permitido = JOGOS_PERMITIDOS.get(jogo)
    if permitido is None:
        raise JogoNaoPermitido(
            f"O agente só joga jogos offline da lista permitida: {', '.join(JOGOS_PERMITIDOS)}."
        )
    return permitido
