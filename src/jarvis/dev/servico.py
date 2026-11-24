"""Estado da parte de programação: lista de projetos (com cache) e o projeto atual.

"Projeto atual" é o último que você abriu ou citou. Se nenhum foi citado
ainda, vale a pasta aberta no VS Code (lida do título da janela).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from jarvis.config import ProgramacaoCfg
from jarvis.dev.projetos import Projeto, buscar_projeto, descobrir_projetos, projeto_do_titulo

log = logging.getLogger(__name__)

CACHE_S = 600
_DESANEXADO = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def _titulos_reais() -> list[str]:
    from jarvis import winapi

    try:
        return winapi.titulos_de_janelas()
    except Exception:
        return []


class ServicoDev:
    def __init__(
        self,
        cfg: ProgramacaoCfg,
        relogio: Callable[[], float] = time.monotonic,
        titulos: Callable[[], list[str]] = _titulos_reais,
    ) -> None:
        self.cfg = cfg
        self._relogio = relogio
        self._titulos = titulos
        self._projetos: list[Projeto] | None = None
        self._lido_em = 0.0
        self._trava = threading.Lock()
        self.atual: Projeto | None = None
        self._programador = None

    def programador(self, cfg):
        """O Programador (modelos de código), criado só na primeira vez que é usado."""
        if self._programador is None:
            from jarvis.dev.programador import criar_programador

            self._programador = criar_programador(cfg)
        return self._programador

    @property
    def rascunhos(self) -> Path:
        return Path(os.path.expandvars(self.cfg.pasta_rascunhos)).expanduser()

    def definir_projetos(self, projetos: list[Projeto]) -> None:
        with self._trava:
            self._projetos = list(projetos)
            self._lido_em = self._relogio()

    def projetos(self, forcar: bool = False) -> list[Projeto]:
        with self._trava:
            vencido = self._relogio() - self._lido_em > CACHE_S
            if self._projetos is not None and not forcar and not vencido:
                return list(self._projetos)
        projetos = descobrir_projetos(self.cfg.pastas_projetos, self.cfg.profundidade)
        self.definir_projetos(projetos)
        return projetos

    def buscar(self, nome: str) -> Projeto | None:
        projeto = buscar_projeto(nome, self.projetos())
        if projeto is None:  # pode ser um projeto criado agora: procura de novo
            projeto = buscar_projeto(nome, self.projetos(forcar=True))
        return projeto

    def resolver(self, nome: str | None) -> Projeto | None:
        """Projeto citado; senão o atual; senão o aberto no VS Code."""
        if nome:
            projeto = self.buscar(nome)
            if projeto is not None:
                self.atual = projeto
            return projeto
        if self.atual is not None:
            return self.atual
        for titulo in self._titulos():
            pasta = projeto_do_titulo(titulo)
            if pasta and (projeto := buscar_projeto(pasta, self.projetos(), minima=95)):
                self.atual = projeto
                return projeto
        return None


def abrir_no_editor(*caminhos: Path, diff: bool = False) -> None:
    """Abre pastas ou arquivos no VS Code (`diff=True`: compara dois arquivos lado a lado).

    Chama o Code.exe direto (e não o `code.cmd`) para o caminho nunca passar pelo
    cmd.exe, que interpretaria caracteres como & e %.
    """
    code = shutil.which("code")
    if code is None:
        raise FileNotFoundError("VS Code (comando 'code') não encontrado")
    executavel = Path(code).resolve().parent.parent / "Code.exe"
    if not executavel.exists():
        raise FileNotFoundError("Code.exe não encontrado")
    argumentos = ["--diff"] if diff else []
    argumentos += [str(c) for c in caminhos]
    subprocess.Popen([str(executavel), *argumentos], creationflags=_DESANEXADO, close_fds=True)


def abrir_no_explorer(caminho: Path) -> None:
    if caminho.is_file():
        subprocess.Popen(["explorer.exe", "/select,", str(caminho)])
    else:
        subprocess.Popen(["explorer.exe", str(caminho)])


def abrir_terminal(pasta: Path) -> None:
    terminal = shutil.which("wt")
    if terminal:
        subprocess.Popen([terminal, "-d", str(pasta)], creationflags=_DESANEXADO, close_fds=True)
        return
    subprocess.Popen(
        ["cmd.exe"], cwd=pasta, creationflags=subprocess.CREATE_NEW_CONSOLE, close_fds=True
    )
