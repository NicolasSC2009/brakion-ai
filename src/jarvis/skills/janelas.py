"""Janelas: trocar, minimizar, maximizar, encaixar e fechar.

Fechar manda o mesmo pedido do X da janela (o programa ainda pode perguntar se
quer salvar) e sempre pede confirmação. O próprio Jarvis e o Explorador nunca
entram no "fechar as outras".
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from pydantic import Field

from jarvis import winapi
from jarvis.pc.janelas import NUNCA_FECHAR, Janela, buscar_janela, janelas_abertas
from jarvis.skills.base import Risco, SkillContext, SkillResult, skill

NomeJanela = Annotated[
    str | None,
    Field(
        description="Programa ou título da janela (ex.: chrome). Omita para a janela atual.",
        max_length=80,
    ),
]


def _janela(nome: str | None) -> Janela | SkillResult:
    janelas = janelas_abertas()
    if nome:
        janela = buscar_janela(nome, janelas)
        return janela or SkillResult(False, f"Não encontrei nenhuma janela de {nome} aberta.")
    em_foco = winapi.janela_em_foco()
    for janela in janelas:
        if janela.hwnd == em_foco:
            return janela
    return SkillResult(False, "Não sei qual janela: diga o nome do programa.")


@skill("listar_janelas")
def listar_janelas() -> SkillResult:
    """Lista as janelas abertas."""
    janelas = janelas_abertas()
    if not janelas:
        return SkillResult(True, "Não há janelas abertas.")
    nomes = [f"{j.nome}: {j.titulo[:50]}" for j in janelas[:15]]
    return SkillResult(True, f"{len(janelas)} janelas abertas", {"janelas": nomes})


@skill("focar_janela")
def focar_janela(
    nome: Annotated[str, Field(description="Programa ou título da janela.", max_length=80)],
) -> SkillResult:
    """Traz uma janela aberta para a frente ("muda para o Chrome")."""
    janela = _janela(nome)
    if isinstance(janela, SkillResult):
        return janela
    winapi.focar_hwnd(janela.hwnd)
    return SkillResult(True, f"{janela.nome} na frente")


_ACOES = {
    "minimizar": "minimizado",
    "maximizar": "maximizado",
    "restaurar": "restaurado",
    "esquerda": "na metade esquerda",
    "direita": "na metade direita",
    "cima": "na metade de cima",
    "baixo": "na metade de baixo",
}


@skill("ajustar_janela")
def ajustar_janela(
    acao: Annotated[
        Literal["minimizar", "maximizar", "restaurar", "esquerda", "direita", "cima", "baixo"],
        Field(description="esquerda/direita/cima/baixo encaixam na metade da tela."),
    ],
    nome: NomeJanela = None,
) -> SkillResult:
    """Minimiza, maximiza, restaura ou encaixa uma janela na metade da tela."""
    janela = _janela(nome)
    if isinstance(janela, SkillResult):
        return janela
    if acao == "minimizar":
        winapi.mostrar_janela(janela.hwnd, winapi.SW_MINIMIZE)
    elif acao == "maximizar":
        winapi.mostrar_janela(janela.hwnd, winapi.SW_MAXIMIZE)
    elif acao == "restaurar":
        winapi.mostrar_janela(janela.hwnd, winapi.SW_RESTORE)
    else:
        winapi.encaixar_hwnd(janela.hwnd, acao)
        winapi.focar_hwnd(janela.hwnd)
    return SkillResult(True, f"{janela.nome} {_ACOES[acao]}")


@skill("lado_a_lado")
def lado_a_lado(
    esquerda: Annotated[str, Field(description="Janela que fica à esquerda.", max_length=80)],
    direita: Annotated[str, Field(description="Janela que fica à direita.", max_length=80)],
) -> SkillResult:
    """Coloca duas janelas lado a lado, cada uma numa metade da tela."""
    janelas = janelas_abertas()
    a, b = buscar_janela(esquerda, janelas), buscar_janela(direita, janelas)
    faltando = [n for n, j in ((esquerda, a), (direita, b)) if j is None]
    if faltando:
        return SkillResult(False, f"Não encontrei janela de {' nem de '.join(faltando)}.")
    if a.hwnd == b.hwnd:
        return SkillResult(False, "As duas são a mesma janela.")
    winapi.encaixar_hwnd(a.hwnd, "esquerda")
    winapi.encaixar_hwnd(b.hwnd, "direita")
    return SkillResult(True, f"{a.nome} à esquerda e {b.nome} à direita")


@skill("mostrar_area_de_trabalho")
def mostrar_area_de_trabalho() -> SkillResult:
    """Minimiza tudo e mostra a área de trabalho (de novo, traz tudo de volta)."""
    winapi.mostrar_area_de_trabalho()
    return SkillResult(True, "Área de trabalho à mostra")


@skill("fechar_janela", risco=Risco.MEDIO)
async def fechar_janela(ctx: SkillContext, nome: NomeJanela = None) -> SkillResult:
    """Fecha uma janela (como o X; o programa pode perguntar se quer salvar). Pede confirmação."""
    janela = await asyncio.to_thread(_janela, nome)
    if isinstance(janela, SkillResult):
        return janela
    if janela.processo in {"python.exe", "pythonw.exe"}:
        return SkillResult(False, "Essa janela é minha; para me desligar, use a bandeja.")
    pergunta = f"Fechar a janela {janela.nome}: {janela.titulo[:50]}?"
    if ctx.confirmar is None or not await ctx.confirmar(pergunta):
        return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    winapi.fechar_hwnd(janela.hwnd)
    return SkillResult(True, f"Pedi para fechar {janela.nome}")


@skill("fechar_outras_janelas", risco=Risco.ALTO)
async def fechar_outras_janelas(ctx: SkillContext, manter: NomeJanela = None) -> SkillResult:
    """Fecha todas as janelas menos uma (a atual ou a indicada). Pede confirmação."""
    alvo = await asyncio.to_thread(_janela, manter)
    if isinstance(alvo, SkillResult):
        return alvo
    janelas = await asyncio.to_thread(janelas_abertas)
    fechar = [j for j in janelas if j.hwnd != alvo.hwnd and j.processo not in NUNCA_FECHAR]
    if not fechar:
        return SkillResult(True, f"Só o {alvo.nome} está aberto.")
    nomes = ", ".join(sorted({j.nome for j in fechar}))
    pergunta = f"Fechar {len(fechar)} janelas ({nomes}) e deixar só o {alvo.nome}?"
    if ctx.confirmar is None or not await ctx.confirmar(pergunta):
        return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    for janela in fechar:
        winapi.fechar_hwnd(janela.hwnd)
        await asyncio.sleep(0.05)
    return SkillResult(
        True,
        f"Pedi para fechar {len(fechar)} janelas. Se alguma tiver algo não salvo, vai perguntar",
    )
