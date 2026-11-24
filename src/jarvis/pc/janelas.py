"""Janelas abertas: lista, busca pelo nome falado e proteção das que não devem ser fechadas."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from jarvis.skills.web import normalizar_nome

# Como as pessoas chamam cada programa (o título da janela também conta na busca).
NOMES_FALADOS = {
    "chrome.exe": "chrome navegador google",
    "msedge.exe": "edge navegador",
    "firefox.exe": "firefox navegador",
    "opera.exe": "opera navegador",
    "brave.exe": "brave navegador",
    "code.exe": "vs code vscode visual studio code editor",
    "explorer.exe": "explorador pasta arquivos",
    "windowsterminal.exe": "terminal",
    "spotify.exe": "spotify musica",
    "discord.exe": "discord",
    "whatsapp.exe": "whatsapp zap",
    "whatsapp.root.exe": "whatsapp zap",
    "steam.exe": "steam",
    "steamwebhelper.exe": "steam",
    "notepad.exe": "bloco de notas",
    "calculatorapp.exe": "calculadora",
    "winword.exe": "word",
    "excel.exe": "excel planilha",
    "powerpnt.exe": "powerpoint apresentacao",
    "obs64.exe": "obs",
    "claude.exe": "claude",
}
# Terminais: colar texto neles pode executar comandos.
TERMINAIS = {
    "windowsterminal.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "conhost.exe",
    "wsl.exe",
    "bash.exe",
    "mintty.exe",
}
# Janelas que "fechar as outras" nunca fecha: o próprio Jarvis e o Explorador.
NUNCA_FECHAR = {"python.exe", "pythonw.exe", "explorer.exe", "textinputhost.exe"}


@dataclass(frozen=True)
class Janela:
    hwnd: int
    titulo: str
    processo: str  # em minúsculas, ex.: "chrome.exe"

    @property
    def nome(self) -> str:
        """Nome curto para falar: 'Chrome', 'VS Code'..."""
        apelido = NOMES_FALADOS.get(self.processo)
        if self.processo == "code.exe":
            return "VS Code"
        if apelido:
            return apelido.split(" ")[0].capitalize()
        return self.processo.removesuffix(".exe").capitalize()

    @property
    def descricao(self) -> str:
        return normalizar_nome(f"{NOMES_FALADOS.get(self.processo, self.processo)} {self.titulo}")


def _processo_real(pid: int) -> str:
    import psutil

    try:
        return psutil.Process(pid).name().lower()
    except (psutil.Error, OSError):
        return ""


def janelas_abertas(
    listar: Callable[[], list[tuple[int, str, int]]] | None = None,
    processo: Callable[[int], str] | None = None,
) -> list[Janela]:
    """Na ordem do Windows: a de cima (mais recente) primeiro."""
    if listar is None:
        from jarvis import winapi

        listar = winapi.listar_janelas
    processo = processo or _processo_real
    return [Janela(hwnd, titulo, processo(pid)) for hwnd, titulo, pid in listar()]


def buscar_janela(nome: str, janelas: list[Janela]) -> Janela | None:
    from rapidfuzz import fuzz, process

    alvo = normalizar_nome(nome).removeprefix("o ").removeprefix("a ").strip()
    alvo = alvo.removeprefix("janela do ").removeprefix("janela da ").strip()
    if not alvo or not janelas:
        return None
    for janela in janelas:  # a mais recente que contém o nome inteiro
        if f" {alvo} " in f" {janela.descricao} ":
            return janela
    for janela in janelas:
        if alvo in janela.descricao:
            return janela
    descricoes = [j.descricao for j in janelas]
    melhor = process.extractOne(alvo, descricoes, scorer=fuzz.partial_ratio, score_cutoff=85)
    return janelas[melhor[2]] if melhor else None
