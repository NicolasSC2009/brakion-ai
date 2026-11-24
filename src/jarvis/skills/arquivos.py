"""Arquivos e pastas: abrir pastas, procurar, abrir, apagar (Lixeira) e organizar Downloads.

Executáveis nunca são abertos pelo Jarvis (ele mostra na pasta e você decide).
Apagar vai sempre para a Lixeira e pede confirmação.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path
from typing import Annotated

from pydantic import Field

from jarvis import winapi
from jarvis.config import RAIZ_PROJETO
from jarvis.pc import arquivos as pc
from jarvis.skills.base import Risco, SkillContext, SkillResult, skill

REGISTRO_ORGANIZACAO = RAIZ_PROJETO / "data" / "organizacao_downloads.json"

NomePasta = Annotated[
    str,
    Field(
        description="downloads, documentos, área de trabalho, imagens, vídeos ou músicas.",
        max_length=40,
    ),
]
NomeArquivo = Annotated[
    str | None,
    Field(description="Nome (ou parte do nome) do arquivo.", max_length=120),
]
Numero = Annotated[
    int | None,
    Field(description="Número do arquivo na última busca (1 = o primeiro).", ge=1, le=10),
]


class MemoriaArquivos:
    """Guarda o resultado da última busca, para "abre o segundo"."""

    def __init__(self, pastas: dict[str, Path] | None = None) -> None:
        self.pastas = pastas or pc.pastas_do_usuario()
        self.ultimos: list[pc.Achado] = []


def _memoria(ctx: SkillContext) -> MemoriaArquivos:
    if ctx.pc is None:
        ctx.pc = MemoriaArquivos()
    return ctx.pc


def _descrever(achado: pc.Achado, casa: Path) -> str:
    try:
        local = achado.caminho.parent.relative_to(casa).as_posix()
    except ValueError:
        local = str(achado.caminho.parent)
    return f"{achado.caminho.name} (em {local}, {pc.tamanho_legivel(achado.tamanho)})"


def _escolher(ctx: SkillContext, nome: str | None, numero: int | None) -> pc.Achado | SkillResult:
    memoria = _memoria(ctx)
    if numero is not None:
        if numero > len(memoria.ultimos):
            return SkillResult(False, "Não tenho esse número na última busca.")
        return memoria.ultimos[numero - 1]
    if not nome:
        return SkillResult(False, "Diga o nome do arquivo.")
    achados = pc.procurar(nome, memoria.pastas.values())
    memoria.ultimos = achados
    if not achados:
        return SkillResult(False, f"Não encontrei nenhum arquivo com {nome} no nome.")
    if len(achados) > 1:
        casa = memoria.pastas["downloads"].parent
        lista = "; ".join(f"{i}: {_descrever(a, casa)}" for i, a in enumerate(achados, 1))
        return SkillResult(False, f"Achei {len(achados)} arquivos. Qual deles? {lista}")
    return achados[0]


def _seguro(ctx: SkillContext, caminho: Path) -> bool:
    return pc.dentro_das_pastas(caminho, _memoria(ctx).pastas.values())


@skill("abrir_pasta")
def abrir_pasta(ctx: SkillContext, pasta: NomePasta) -> SkillResult:
    """Abre uma pasta do usuário no Explorador (Downloads, Documentos, Área de Trabalho...)."""
    achada = pc.achar_pasta(pasta, _memoria(ctx).pastas)
    if achada is None:
        return SkillResult(False, f"Não conheço a pasta {pasta}.")
    nome, caminho = achada
    os.startfile(caminho)  # type: ignore[attr-defined]
    return SkillResult(True, f"Pasta {nome} aberta")


@skill("procurar_arquivo")
def procurar_arquivo(
    ctx: SkillContext,
    nome: Annotated[str, Field(description="Nome ou parte do nome.", min_length=2, max_length=120)],
    pasta: Annotated[str | None, Field(description="Limitar a uma pasta.", max_length=40)] = None,
) -> SkillResult:
    """Procura arquivos pelo nome nas pastas do usuário (os mais recentes primeiro)."""
    memoria = _memoria(ctx)
    pastas = list(memoria.pastas.values())
    if pasta:
        achada = pc.achar_pasta(pasta, memoria.pastas)
        if achada is None:
            return SkillResult(False, f"Não conheço a pasta {pasta}.")
        pastas = [achada[1]]
    achados = pc.procurar(nome, pastas)
    memoria.ultimos = achados
    if not achados:
        return SkillResult(True, f"Não encontrei nenhum arquivo com {nome} no nome.")
    casa = memoria.pastas["downloads"].parent
    lista = [f"{i}: {_descrever(a, casa)}" for i, a in enumerate(achados, 1)]
    return SkillResult(True, f"Achei {len(achados)}", {"arquivos": lista})


@skill("abrir_arquivo")
def abrir_arquivo(
    ctx: SkillContext, nome: NomeArquivo = None, numero: Numero = None
) -> SkillResult:
    """Abre um arquivo com o programa padrão. Programas e instaladores só são mostrados na pasta."""
    achado = _escolher(ctx, nome, numero)
    if isinstance(achado, SkillResult):
        return achado
    if not _seguro(ctx, achado.caminho) or not achado.caminho.exists():
        return SkillResult(False, "Esse arquivo não está mais lá.")
    if pc.eh_executavel(achado.caminho):
        subprocess.Popen(["explorer.exe", "/select,", str(achado.caminho)])
        return SkillResult(
            True,
            f"{achado.caminho.name} é um programa: não rodo programas, mas mostrei ele na pasta",
        )
    os.startfile(achado.caminho)  # type: ignore[attr-defined]
    return SkillResult(True, f"{achado.caminho.name} aberto")


@skill("mostrar_arquivo_na_pasta")
def mostrar_arquivo_na_pasta(
    ctx: SkillContext, nome: NomeArquivo = None, numero: Numero = None
) -> SkillResult:
    """Abre a pasta onde o arquivo está, com ele selecionado."""
    achado = _escolher(ctx, nome, numero)
    if isinstance(achado, SkillResult):
        return achado
    subprocess.Popen(["explorer.exe", "/select,", str(achado.caminho)])
    return SkillResult(True, f"Mostrando {achado.caminho.name} na pasta")


@skill("apagar_arquivo", risco=Risco.MEDIO)
async def apagar_arquivo(
    ctx: SkillContext, nome: NomeArquivo = None, numero: Numero = None
) -> SkillResult:
    """Manda um arquivo para a Lixeira (dá para restaurar). Pede confirmação."""
    achado = await asyncio.to_thread(_escolher, ctx, nome, numero)
    if isinstance(achado, SkillResult):
        return achado
    caminho = achado.caminho
    if not _seguro(ctx, caminho) or not caminho.is_file():
        return SkillResult(False, "Só apago arquivos das suas pastas pessoais.")
    pergunta = f"Mandar {caminho.name} ({pc.tamanho_legivel(achado.tamanho)}) para a Lixeira?"
    if ctx.confirmar is None or not await ctx.confirmar(pergunta):
        return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    try:
        await asyncio.to_thread(winapi.mandar_para_lixeira, str(caminho))
    except OSError:
        return SkillResult(False, "O Windows não deixou mandar esse arquivo para a Lixeira.")
    _memoria(ctx).ultimos = [a for a in _memoria(ctx).ultimos if a.caminho != caminho]
    return SkillResult(True, f"{caminho.name} foi para a Lixeira; dá para restaurar de lá")


@skill("maiores_arquivos")
def maiores_arquivos(ctx: SkillContext, pasta: NomePasta = "downloads") -> SkillResult:
    """Os maiores arquivos de uma pasta (para liberar espaço)."""
    achada = pc.achar_pasta(pasta, _memoria(ctx).pastas)
    if achada is None:
        return SkillResult(False, f"Não conheço a pasta {pasta}.")
    nome, caminho = achada
    achados: list[pc.Achado] = []
    fim = time.monotonic() + 4
    for raiz, dirs, arquivos in os.walk(caminho):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() != "node_modules"]
        for arquivo in arquivos:
            try:
                info = os.stat(os.path.join(raiz, arquivo))
            except OSError:
                continue
            achados.append(pc.Achado(Path(raiz) / arquivo, info.st_mtime, info.st_size))
        if time.monotonic() > fim:
            break
    achados.sort(key=lambda a: a.tamanho, reverse=True)
    _memoria(ctx).ultimos = achados[:5]
    casa = _memoria(ctx).pastas["downloads"].parent
    lista = [f"{i}: {_descrever(a, casa)}" for i, a in enumerate(achados[:5], 1)]
    total = pc.tamanho_legivel(sum(a.tamanho for a in achados))
    return SkillResult(True, f"A pasta {nome} tem {total}. Os maiores", {"arquivos": lista})


@skill("organizar_downloads", risco=Risco.MEDIO)
async def organizar_downloads(ctx: SkillContext) -> SkillResult:
    """Organiza os arquivos soltos de Downloads em pastas por tipo. Mostra o plano e confirma."""
    pasta = _memoria(ctx).pastas["downloads"]
    plano = await asyncio.to_thread(pc.planejar_organizacao, pasta)
    if not plano:
        return SkillResult(True, "A pasta Downloads já está organizada.")
    pergunta = (
        f"Vou mover {len(plano)} arquivos: {pc.resumir_plano(plano)}. Nada é apagado e "
        "dá para desfazer. Organizo?"
    )
    if ctx.confirmar is None or not await ctx.confirmar(pergunta):
        return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    movidos, falhas = await asyncio.to_thread(pc.executar_plano, plano, REGISTRO_ORGANIZACAO)
    mensagem = f"Organizei {movidos} arquivos em Downloads. Para voltar, diga desfaz a organização"
    if falhas:
        mensagem += f". {falhas} não puderam ser movidos (abertos em outro programa?)"
    return SkillResult(True, mensagem)


@skill("desfazer_organizacao")
def desfazer_organizacao() -> SkillResult:
    """Desfaz a última organização dos Downloads (cada arquivo volta para onde estava)."""
    voltaram, falhas = pc.desfazer(REGISTRO_ORGANIZACAO)
    if voltaram == 0 and falhas == 0:
        return SkillResult(False, "Não há organização para desfazer.")
    mensagem = f"{voltaram} arquivos voltaram para onde estavam"
    if falhas:
        mensagem += f". {falhas} já tinham sido mexidos e ficaram onde estão"
    return SkillResult(True, mensagem)
