"""Volume do sistema (pycaw) e controle de mídia (teclas multimídia).

As teclas multimídia (tocar/pausar, próxima, anterior) funcionam com
qualquer player que as aceite: Spotify, YouTube no navegador, etc.

O pycaw usa COM; as skills rodam em threads do `asyncio.to_thread`, então
cada chamada inicializa o COM na própria thread.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar

from pydantic import Field

from jarvis import winapi
from jarvis.skills.base import SkillResult, skill

PASSO = 10
T = TypeVar("T")


def _com_volume(acao: Callable[[Any], T]) -> T:
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()
    try:
        return acao(AudioUtilities.GetSpeakers().EndpointVolume)
    finally:
        comtypes.CoUninitialize()


def ler_volume() -> tuple[int, bool]:
    return _com_volume(lambda v: (round(v.GetMasterVolumeLevelScalar() * 100), bool(v.GetMute())))


def definir_volume(percentual: int) -> None:
    def aplicar(v: Any) -> None:
        v.SetMasterVolumeLevelScalar(max(0, min(100, percentual)) / 100, None)
        if percentual > 0:
            v.SetMute(0, None)

    _com_volume(aplicar)


def definir_mudo(mudo: bool) -> None:
    _com_volume(lambda v: v.SetMute(1 if mudo else 0, None))


def calcular_volume(atual: int, acao: str, valor: int | None) -> int:
    """Novo volume (0 a 100) para aumentar/diminuir/definir. Separado para testar."""
    passo = valor if valor is not None else PASSO
    if acao == "aumentar":
        return min(100, atual + passo)
    if acao == "diminuir":
        return max(0, atual - passo)
    if acao == "definir":
        if valor is None:
            raise ValueError("Para definir o volume, diga o valor.")
        return max(0, min(100, valor))
    raise ValueError(acao)


@skill("volume")
def volume(
    acao: Annotated[
        Literal["aumentar", "diminuir", "definir", "mudo", "tirar_mudo", "consultar"],
        Field(description="O que fazer com o volume do computador."),
    ],
    valor: Annotated[
        int | None,
        Field(
            description="Para 'definir': o volume em %. "
            "Para aumentar/diminuir: o passo (padrão 10).",
            ge=0,
            le=100,
        ),
    ] = None,
) -> SkillResult:
    """Controla o volume do computador: aumentar, diminuir, definir em %, mudo ou consultar."""
    atual, mudo = ler_volume()
    if acao == "consultar":
        estado = " e está no mudo" if mudo else ""
        return SkillResult(True, f"O volume está em {atual}%{estado}", {"volume": atual})
    if acao in ("mudo", "tirar_mudo"):
        definir_mudo(acao == "mudo")
        return SkillResult(True, "Som no mudo" if acao == "mudo" else "Som de volta")
    try:
        novo = calcular_volume(atual, acao, valor)
    except ValueError as erro:
        return SkillResult(False, str(erro))
    definir_volume(novo)
    return SkillResult(True, f"Volume em {novo}%", {"volume": novo})


_TECLAS = {
    "tocar_pausar": (winapi.VK_MEDIA_PLAY_PAUSE, "Pronto"),
    "proxima": (winapi.VK_MEDIA_NEXT_TRACK, "Próxima faixa"),
    "anterior": (winapi.VK_MEDIA_PREV_TRACK, "Faixa anterior"),
}


@skill("midia")
def midia(
    acao: Annotated[
        Literal["tocar_pausar", "proxima", "anterior"],
        Field(description="tocar_pausar alterna entre tocar e pausar."),
    ],
) -> SkillResult:
    """Controla o player de música ou vídeo: tocar/pausar, próxima ou anterior."""
    tecla, mensagem = _TECLAS[acao]
    winapi.tecla_de_midia(tecla)
    return SkillResult(True, mensagem)
