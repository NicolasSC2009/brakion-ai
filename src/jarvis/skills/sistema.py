"""Bloquear, suspender, reiniciar e desligar. TODAS pedem confirmação.

Reiniciar e desligar são agendados para daqui a 60 segundos (o Windows
mostra o aviso), o que dá tempo de dizer "cancela o desligamento".
"""

from __future__ import annotations

from jarvis import winapi
from jarvis.skills.base import Risco, SkillResult, skill

ATRASO_S = 60


@skill(
    "bloquear_tela",
    risco=Risco.MEDIO,
    requer_confirmacao=True,
    pergunta_confirmacao="Bloquear a tela?",
)
def bloquear_tela() -> SkillResult:
    """Bloqueia a tela do Windows (volta com a senha ou PIN)."""
    winapi.bloquear_tela()
    return SkillResult(True, "Tela bloqueada")


@skill(
    "suspender",
    risco=Risco.ALTO,
    requer_confirmacao=True,
    pergunta_confirmacao="Colocar o computador para dormir agora?",
)
def suspender() -> SkillResult:
    """Coloca o computador em suspensão (modo de espera)."""
    winapi.suspender()
    return SkillResult(True, "Suspendendo")


def _agendar(argumento: str, acao: str) -> SkillResult:
    resultado = winapi.executar(["shutdown", argumento, "/t", str(ATRASO_S)])
    if resultado.returncode != 0:
        return SkillResult(False, f"O Windows não aceitou {acao}.")
    return SkillResult(
        True, f"O computador vai {acao} em um minuto. Diga cancela o desligamento se mudar de ideia"
    )


@skill(
    "reiniciar",
    risco=Risco.ALTO,
    requer_confirmacao=True,
    pergunta_confirmacao="Reiniciar o computador em um minuto? Salve o que estiver aberto.",
)
def reiniciar() -> SkillResult:
    """Reinicia o computador (com 1 minuto de aviso)."""
    return _agendar("/r", "reiniciar")


@skill(
    "desligar",
    risco=Risco.ALTO,
    requer_confirmacao=True,
    pergunta_confirmacao="Desligar o computador em um minuto? Salve o que estiver aberto.",
)
def desligar() -> SkillResult:
    """Desliga o computador (com 1 minuto de aviso)."""
    return _agendar("/s", "desligar")


@skill("cancelar_desligamento")
def cancelar_desligamento() -> SkillResult:
    """Cancela um desligamento ou reinício agendado."""
    resultado = winapi.executar(["shutdown", "/a"])
    if resultado.returncode != 0:
        return SkillResult(False, "Não havia nenhum desligamento agendado.")
    return SkillResult(True, "Desligamento cancelado")
