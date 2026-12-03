"""Execução de programas da lista fechada do config (`programacao.programas_permitidos`).

Garantias:
- nunca usa shell: o comando é uma lista de argumentos, nada é interpretado;
- o programa (primeiro item) precisa estar na lista permitida;
- os argumentos vêm do próprio Jarvis (git, scripts do projeto), validados;
- tem tempo máximo; se estourar, a árvore inteira de processos é encerrada
  (o `npm` abre `cmd` que abre `node`: matar só o primeiro deixaria o resto vivo);
- a saída não vai para o log (pode ter dados do projeto); só o comando e o código.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from jarvis.winapi import _SEM_JANELA

log = logging.getLogger(__name__)

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# Argumento só com caracteres "inofensivos": nada que o cmd.exe trate como
# especial (& | < > ^ % " ;) ao rodar um .cmd como o npm.
ARGUMENTO_SEGURO = re.compile(r"^[\w:.,=/@+-]{1,120}$")
_CARACTERES_DO_CMD = re.compile(r'[&|<>^%";!]')


class ProgramaNaoPermitido(Exception):
    pass


class ProgramaAusente(Exception):
    pass


@dataclass
class Execucao:
    codigo: int | None  # None = estourou o tempo
    saida: str
    segundos: float

    @property
    def ok(self) -> bool:
        return self.codigo == 0

    @property
    def estourou_tempo(self) -> bool:
        return self.codigo is None


def limpar_saida(texto: str) -> str:
    """Tira cores (ANSI), \\r de barras de progresso e linhas vazias repetidas."""
    texto = _ANSI.sub("", texto)
    # split("\n") e não splitlines(): este também quebraria no \r das barras de progresso.
    texto = texto.replace("\r\n", "\n")
    linhas = [linha.rsplit("\r", 1)[-1].rstrip() for linha in texto.split("\n")]
    return "\n".join(linha for linha in linhas if linha.strip())


_LINHA_DE_ERRO = re.compile(r"error|erro|fail|falh|exception|traceback|✗|×", re.IGNORECASE)


def primeiro_erro(texto: str) -> str | None:
    """A primeira linha com cara de erro (para falar sem depender do LLM resumir)."""
    for linha in limpar_saida(texto).splitlines():
        if linha.startswith("> "):  # o npm repete o comando do script assim; não é erro
            continue
        linha = linha.strip(" >│|")
        if _LINHA_DE_ERRO.search(linha) and not re.match(
            r"^npm (ERR!|error) (code|path|command|A complete)", linha
        ):
            return linha[:140]
    return None


def resumir_saida(texto: str, maximo: int = 1500) -> str:
    """O fim da saída (onde ficam os totais) + as primeiras linhas de erro de antes.

    O resultado vai para o LLM, então cabe no limite de tokens do plano grátis.
    """
    texto = limpar_saida(texto)
    if len(texto) <= maximo:
        return texto
    fim = texto[-(maximo * 2 // 3) :]
    fim = fim[fim.find("\n") + 1 :] if "\n" in fim else fim
    inicio = texto[: len(texto) - len(fim)]
    erros = [linha for linha in inicio.splitlines() if _LINHA_DE_ERRO.search(linha)][:8]
    trecho = "\n".join(linha[:200] for linha in erros)
    if trecho:
        return f"{trecho}\n[...]\n{fim}"
    return f"[...]\n{fim}"


def resolver_programa(nome: str, permitidos: Sequence[str]) -> str:
    if nome not in permitidos:
        raise ProgramaNaoPermitido(nome)
    caminho = shutil.which(nome)
    if caminho is None:
        raise ProgramaAusente(nome)
    return caminho


def validar_argumentos(argumentos: Sequence[str]) -> None:
    for argumento in argumentos:
        if not ARGUMENTO_SEGURO.match(argumento):
            raise ValueError(f"argumento recusado: {argumento!r}")


def _ambiente() -> dict[str, str]:
    ambiente = dict(os.environ)
    # Saída sem cores e sem perguntas interativas (ninguém vai responder).
    ambiente.update({"CI": "1", "NO_COLOR": "1", "FORCE_COLOR": "0", "PYTHONIOENCODING": "utf-8"})
    ambiente.pop("VIRTUAL_ENV", None)  # o uv do projeto usa o .venv dele, não o do Jarvis
    return ambiente


def rodar(
    comando: Sequence[str],
    pasta: Path,
    permitidos: Sequence[str],
    timeout_s: float,
    argumentos_livres: Sequence[str] = (),
) -> Execucao:
    """Roda `comando` em `pasta` e devolve código e saída (stdout + stderr juntos).

    `argumentos_livres` são argumentos que não passam pela validação de caracteres
    (ex.: a mensagem de um commit). Só vale para programas que NÃO são .cmd, porque
    é o cmd.exe que interpretaria caracteres especiais.
    """
    programa = resolver_programa(comando[0], permitidos)
    validar_argumentos(comando[1:])
    if argumentos_livres and programa.lower().endswith((".cmd", ".bat")):
        raise ValueError("argumentos livres não são aceitos em scripts .cmd")
    argv = [programa, *comando[1:], *argumentos_livres]
    log.info("Tarefa: %s (em %s)", " ".join(comando), pasta)
    inicio = time.monotonic()
    processo = subprocess.Popen(
        argv,
        cwd=pasta,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_ambiente(),
        creationflags=_SEM_JANELA,
    )
    try:
        saida, _ = processo.communicate(timeout=timeout_s)
        codigo: int | None = processo.returncode
    except subprocess.TimeoutExpired:
        encerrar_arvore(processo.pid)
        saida, _ = processo.communicate()
        codigo = None
    segundos = time.monotonic() - inicio
    log.info("Tarefa terminou: código %s em %.1f s", codigo, segundos)
    return Execucao(codigo, saida or "", segundos)


def encerrar_arvore(pid: int) -> None:
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        capture_output=True,
        creationflags=_SEM_JANELA,
        check=False,
    )


_DESANEXADO = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def abrir_em_terminal(comando: Sequence[str], pasta: Path, permitidos: Sequence[str], titulo: str):
    """Abre um terminal VISÍVEL rodando o comando (servidores: dev, start, watch).

    Fica numa janela sua: você vê a saída e fecha quando quiser (Ctrl+C).
    """
    resolver_programa(comando[0], permitidos)
    validar_argumentos(comando[1:])
    titulo = re.sub(r"[^\w .-]", "", titulo)[:40] or "Brakion"
    if _CARACTERES_DO_CMD.search(str(pasta)):
        raise ValueError("o caminho do projeto tem caracteres que o terminal interpretaria")
    terminal = shutil.which("wt")
    if terminal:
        argv = [terminal, "new-tab", "--title", titulo, "-d", str(pasta), "cmd", "/k", *comando]
        return subprocess.Popen(argv, creationflags=_DESANEXADO, close_fds=True)
    argv = ["cmd", "/c", "start", titulo, "/D", str(pasta), "cmd", "/k", *comando]
    return subprocess.Popen(argv, creationflags=_SEM_JANELA, close_fds=True)
