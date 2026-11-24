"""Descoberta de projetos nas pastas do config e busca pelo nome falado.

Um projeto é uma pasta com um marcador (.git, package.json, pyproject.toml...).
Subprojetos também entram ("frontend" dentro de "DangerMap"), com o nome do
projeto de cima junto, para dar para pedir "o frontend do DangerMap".
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from jarvis.skills.web import normalizar_nome

log = logging.getLogger(__name__)

MARCADORES = (
    ".git",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "go.mod",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "composer.json",
)
_SUFIXOS_MARCADORES = (".sln", ".csproj")
_IGNORAR = {
    "node_modules",
    "venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    "out",
    "target",
    "vendor",
    "site-packages",
    "appdata",
    "coverage",
    "bin",
    "obj",
}
_PALAVRAS_VAZIAS = re.compile(r"\b(?:o|a|os|as|do|da|dos|das|de|meu|minha|projeto|pasta|repo)\b")


@dataclass(frozen=True)
class Projeto:
    nome: str
    caminho: Path
    pai: str | None = None  # nome do projeto que contém este (subprojeto)

    @property
    def rotulo(self) -> str:
        return f"{self.pai} {self.nome}" if self.pai else self.nome

    @property
    def tem_git(self) -> bool:
        return (self.caminho / ".git").exists()


def eh_projeto(pasta: Path) -> bool:
    try:
        nomes = os.listdir(pasta)
    except OSError:
        return False
    return any(n in MARCADORES or n.endswith(_SUFIXOS_MARCADORES) for n in nomes)


def _subpastas(pasta: Path) -> list[Path]:
    try:
        with os.scandir(pasta) as itens:
            return sorted(
                Path(item.path)
                for item in itens
                if item.is_dir(follow_symlinks=False)
                and not item.name.startswith((".", "$", "_"))
                and item.name.lower() not in _IGNORAR
            )
    except OSError:
        return []


def descobrir_projetos(pastas: Iterable[str | Path], profundidade: int = 3) -> list[Projeto]:
    """Procura projetos até `profundidade` níveis abaixo de cada pasta (a pasta em si não conta)."""
    encontrados: dict[Path, Projeto] = {}

    def visitar(pasta: Path, nivel: int, pai: Projeto | None) -> None:
        if nivel > profundidade:
            return
        for sub in _subpastas(pasta):
            atual = pai
            if eh_projeto(sub):
                chave = sub.resolve()
                if chave not in encontrados:
                    encontrados[chave] = Projeto(sub.name, sub, pai.nome if pai else None)
                atual = encontrados[chave]
            visitar(sub, nivel + 1, atual)

    for base in pastas:
        raiz = Path(os.path.expandvars(str(base))).expanduser()
        if raiz.is_dir():
            visitar(raiz, 1, None)
    log.info("Projetos encontrados: %d", len(encontrados))
    return sorted(encontrados.values(), key=lambda p: (p.pai is not None, p.rotulo.lower()))


def _chave(texto: str) -> str:
    texto = _PALAVRAS_VAZIAS.sub(" ", normalizar_nome(texto).replace("-", " ").replace("_", " "))
    return " ".join(texto.split())


def buscar_projeto(nome: str, projetos: list[Projeto], minima: int = 75) -> Projeto | None:
    """Nome exato primeiro (sem espaços também: "danger map" = "DangerMap"); senão, aproximado."""
    from rapidfuzz import fuzz, process

    if not projetos:
        return None
    alvo = _chave(nome)
    if not alvo:
        return None
    juntos = alvo.replace(" ", "")
    for projeto in projetos:  # já vêm com os de cima primeiro
        for forma in (_chave(projeto.nome), _chave(projeto.rotulo)):
            if alvo == forma or juntos == forma.replace(" ", ""):
                return projeto
    rotulos = [_chave(p.rotulo) for p in projetos]
    melhor = process.extractOne(alvo, rotulos, scorer=fuzz.token_sort_ratio, score_cutoff=minima)
    if melhor is None:
        melhor = process.extractOne(alvo, rotulos, scorer=fuzz.WRatio, score_cutoff=minima + 10)
    return projetos[melhor[2]] if melhor else None


def projeto_do_titulo(titulo: str) -> str | None:
    """'app.py - jarvis - Visual Studio Code' → 'jarvis' (a pasta aberta no VS Code)."""
    partes = [p.strip() for p in titulo.split(" - ")]
    if len(partes) < 2 or not partes[-1].startswith("Visual Studio Code"):
        return None
    pasta = partes[-2]
    return re.sub(r"\s*\[.*\]$", "", pasta) or None  # tira "[WSL]", "[Administrador]"...
