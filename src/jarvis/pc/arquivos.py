"""Arquivos do usuário: pastas conhecidas, busca pelo nome e organização dos Downloads.

Regras:
- a busca e as ações ficam dentro das pastas do usuário (Área de Trabalho,
  Documentos, Downloads, Imagens, Vídeos, Músicas), nunca no sistema;
- abrir um arquivo executável (.exe, .bat, .msi...) é recusado: em vez de rodar,
  o Jarvis mostra o arquivo na pasta, e quem decide é você;
- apagar é sempre para a Lixeira (dá para restaurar) e com confirmação;
- organizar os Downloads mostra o plano antes, nunca sobrescreve e guarda o que
  moveu, para dar para desfazer.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from jarvis.skills.web import normalizar_nome

EXECUTAVEIS = {
    ".exe", ".msi", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
    ".wsh", ".scr", ".pif", ".hta", ".jar", ".lnk", ".reg", ".cpl", ".msc", ".appx",
    ".msix", ".appinstaller", ".url", ".application", ".gadget", ".inf", ".py", ".pyw",
    ".pyz", ".pyc", ".sh", ".bash", ".psm1", ".ws", ".msp", ".mst", ".settingcontent-ms",
}  # fmt: skip
_IGNORAR = {"node_modules", ".git", ".venv", "venv", "__pycache__", "appdata", "$recycle.bin"}

CATEGORIAS: dict[str, tuple[str, ...]] = {
    "Imagens": (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic", ".ico", ".tiff"),
    "Documentos": (".pdf", ".doc", ".docx", ".odt", ".txt", ".rtf", ".md", ".epub"),
    "Planilhas": (".xls", ".xlsx", ".ods", ".csv"),
    "Apresentacoes": (".ppt", ".pptx", ".odp"),
    "Videos": (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm"),
    "Audio": (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus"),
    "Compactados": (".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"),
    "Instaladores": (".exe", ".msi", ".msix", ".appx", ".apk"),
    "Codigo": (".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".c", ".cpp", ".sql"),
    "Fontes": (".ttf", ".otf", ".woff", ".woff2"),
}  # fmt: skip
_POR_EXTENSAO = {ext: pasta for pasta, exts in CATEGORIAS.items() for ext in exts}
# Download em andamento ou arquivo do sistema: nunca mexe.
_NAO_MOVER = {".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload"}
_NOMES_DO_SISTEMA = {"desktop.ini", "thumbs.db"}
RECENTE_S = 120  # arquivo mexido nos últimos 2 min pode estar baixando ainda


def pastas_do_usuario(casa: Path | None = None) -> dict[str, Path]:
    casa = casa or Path.home()
    return {
        "area de trabalho": casa / "Desktop",
        "documentos": casa / "Documents",
        "downloads": casa / "Downloads",
        "imagens": casa / "Pictures",
        "videos": casa / "Videos",
        "musicas": casa / "Music",
    }


SINONIMOS_PASTAS = {
    "desktop": "area de trabalho",
    "documento": "documentos",
    "download": "downloads",
    "baixados": "downloads",
    "fotos": "imagens",
    "imagem": "imagens",
    "video": "videos",
    "musica": "musicas",
}


def achar_pasta(nome: str, pastas: dict[str, Path]) -> tuple[str, Path] | None:
    # Tira "a", "minha", "pasta de"... em qualquer ordem ("a minha pasta de downloads").
    chave = re.sub(
        r"^(?:(?:a|o|os|as|minha|minhas|meu|meus|pasta|de|da|do|dos|das)\s+)+",
        "",
        normalizar_nome(nome),
    )
    chave = SINONIMOS_PASTAS.get(chave, chave)
    if chave in pastas:
        return chave, pastas[chave]
    return None


def dentro_das_pastas(caminho: Path, pastas: Iterable[Path]) -> bool:
    alvo = caminho.resolve()
    return any(alvo.is_relative_to(p.resolve()) for p in pastas if p.exists())


@dataclass(frozen=True)
class Achado:
    caminho: Path
    modificado: float
    tamanho: int


def procurar(
    nome: str,
    pastas: Iterable[Path],
    limite_s: float = 4.0,
    maximo: int = 5,
    profundidade: int = 6,
) -> list[Achado]:
    """Arquivos cujo nome contém o termo (sem acento/caixa), os mais recentes primeiro."""
    termo = normalizar_nome(nome).replace(" ", "")
    if not termo:
        return []
    fim = time.monotonic() + limite_s
    achados: list[Achado] = []

    def visitar(pasta: Path, nivel: int) -> None:
        if nivel > profundidade or time.monotonic() > fim:
            return
        try:
            itens = list(os.scandir(pasta))
        except OSError:
            return
        for item in itens:
            nome_item = item.name
            if nome_item.startswith(".") or nome_item.lower() in _IGNORAR:
                continue
            if item.is_dir(follow_symlinks=False):
                visitar(Path(item.path), nivel + 1)
            elif termo in normalizar_nome(nome_item).replace(" ", ""):
                try:
                    info = item.stat()
                except OSError:
                    continue
                achados.append(Achado(Path(item.path), info.st_mtime, info.st_size))

    for pasta in pastas:
        if pasta.is_dir():
            visitar(pasta, 1)
    achados.sort(key=lambda a: a.modificado, reverse=True)
    return achados[:maximo]


def eh_executavel(caminho: Path) -> bool:
    return caminho.suffix.lower() in EXECUTAVEIS


def tamanho_legivel(n: int) -> str:
    for unidade, base in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= base:
            valor = n / base
            return (
                f"{valor:.1f} {unidade}".replace(".", ",")
                if valor < 10
                else f"{valor:.0f} {unidade}"
            )
    return f"{n} bytes"


# ----------------------------------------------------------- organizar Downloads


@dataclass(frozen=True)
class Movimento:
    origem: Path
    destino: Path


def _destino_livre(destino: Path, reservados: set[Path]) -> Path:
    candidato = destino
    n = 2
    while candidato.exists() or candidato in reservados:
        candidato = destino.with_name(f"{destino.stem} ({n}){destino.suffix}")
        n += 1
    return candidato


def planejar_organizacao(pasta: Path, agora: float | None = None) -> list[Movimento]:
    """O que seria movido (só arquivos soltos na raiz; subpastas ficam como estão)."""
    agora = time.time() if agora is None else agora
    plano: list[Movimento] = []
    reservados: set[Path] = set()
    for item in sorted(pasta.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file() or item.name.lower() in _NOMES_DO_SISTEMA:
            continue
        if item.name.startswith(".") or item.suffix.lower() in _NAO_MOVER:
            continue
        try:
            if agora - item.stat().st_mtime < RECENTE_S:
                continue
        except OSError:
            continue
        categoria = _POR_EXTENSAO.get(item.suffix.lower(), "Outros")
        destino = _destino_livre(pasta / categoria / item.name, reservados)
        reservados.add(destino)
        plano.append(Movimento(item, destino))
    return plano


def resumir_plano(plano: list[Movimento]) -> str:
    contagem = Counter(m.destino.parent.name for m in plano)
    partes = [f"{n} para {pasta}" for pasta, n in contagem.most_common()]
    return ", ".join(partes)


def executar_plano(plano: list[Movimento], registro: Path) -> tuple[int, int]:
    """Move e guarda o que moveu em `registro` (para desfazer). Devolve (movidos, falhas)."""
    feitos: list[dict[str, str]] = []
    falhas = 0
    for movimento in plano:
        try:
            if movimento.destino.exists() or not movimento.origem.exists():
                falhas += 1
                continue
            movimento.destino.parent.mkdir(exist_ok=True)
            shutil.move(str(movimento.origem), str(movimento.destino))
            feitos.append({"origem": str(movimento.origem), "destino": str(movimento.destino)})
        except OSError:
            falhas += 1
    registro.parent.mkdir(parents=True, exist_ok=True)
    registro.write_text(
        json.dumps({"quando": time.time(), "movimentos": feitos}, ensure_ascii=False),
        encoding="utf-8",
    )
    return len(feitos), falhas


def desfazer(registro: Path) -> tuple[int, int]:
    """Volta cada arquivo para onde estava (se ainda estiver no destino). (voltaram, falhas)."""
    if not registro.exists():
        return 0, 0
    dados = json.loads(registro.read_text(encoding="utf-8"))
    voltaram = falhas = 0
    pastas_criadas: set[Path] = set()
    for item in reversed(dados.get("movimentos", [])):
        origem, destino = Path(item["origem"]), Path(item["destino"])
        if not destino.exists() or origem.exists():
            falhas += 1
            continue
        try:
            shutil.move(str(destino), str(origem))
            voltaram += 1
            pastas_criadas.add(destino.parent)
        except OSError:
            falhas += 1
    for pasta in pastas_criadas:  # tira as subpastas que ficaram vazias
        with contextlib.suppress(OSError):
            pasta.rmdir()
    registro.unlink()
    return voltaram, falhas
