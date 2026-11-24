"""Git com comandos fixos. O Jarvis nunca faz push, reset, checkout ou rebase.

Leitura: status, histórico, mudanças (diff resumido).
Escrita, sempre com confirmação na skill: `pull --ff-only` (não cria merge
nem mexe em mudanças locais) e `commit`.

No commit com arquivos novos, os nomes vêm do próprio `git status` (não do
LLM) e arquivos com cara de segredo (.env, chaves) nunca são adicionados.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from jarvis.dev.executor import Execucao, rodar

TIMEOUT_LEITURA_S = 20
TIMEOUT_REDE_S = 90

_SEGREDO = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.(pem|key|pfx|p12)|id_rsa.*|id_ed25519.*|credentials?.*\.json"
    r"|secrets?\..*|.*\.keystore)$",
    re.IGNORECASE,
)


def parece_segredo(caminho: str) -> bool:
    # .env.example é modelo sem valores: pode ir para o git.
    if caminho.lower().endswith((".example", ".sample", ".template")):
        return False
    return bool(_SEGREDO.search(caminho.replace("\\", "/")))


@dataclass
class StatusGit:
    ramo: str = ""
    upstream: str | None = None
    a_frente: int = 0
    atras: int = 0
    modificados: list[str] = field(default_factory=list)
    novos_adicionados: list[str] = field(default_factory=list)
    apagados: list[str] = field(default_factory=list)
    nao_rastreados: list[str] = field(default_factory=list)
    conflitos: list[str] = field(default_factory=list)

    @property
    def limpo(self) -> bool:
        return not (
            self.modificados
            or self.novos_adicionados
            or self.apagados
            or self.nao_rastreados
            or self.conflitos
        )

    @property
    def rastreados_alterados(self) -> int:
        return len(self.modificados) + len(self.novos_adicionados) + len(self.apagados)


def interpretar_status(texto: str) -> StatusGit:
    """Lê a saída de `git status --porcelain=v1 -b`."""
    status = StatusGit()
    for linha in texto.splitlines():
        if linha.startswith("## "):
            cabecalho = linha[3:]
            ramo, _, resto = cabecalho.partition("...")
            ramo = re.sub(r"^(No commits yet on |Initial commit on )", "", ramo).split(" ")[0]
            status.ramo = "desanexado" if ramo.startswith("HEAD") else ramo
            if resto:
                status.upstream = resto.split(" ")[0]
            if m := re.search(r"ahead (\d+)", cabecalho):
                status.a_frente = int(m.group(1))
            if m := re.search(r"behind (\d+)", cabecalho):
                status.atras = int(m.group(1))
            continue
        if len(linha) < 4:
            continue
        xy, caminho = linha[:2], linha[3:]
        if " -> " in caminho:  # renomeado: "antigo -> novo"
            caminho = caminho.split(" -> ", 1)[1]
        caminho = caminho.strip('"')
        if xy == "??":
            status.nao_rastreados.append(caminho)
        elif "U" in xy or xy in ("AA", "DD"):
            status.conflitos.append(caminho)
        elif "D" in xy:
            status.apagados.append(caminho)
        elif xy[0] == "A":
            status.novos_adicionados.append(caminho)
        else:
            status.modificados.append(caminho)
    return status


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def frase_status(status: StatusGit, projeto: str) -> str:
    partes: list[str] = []
    if status.conflitos:
        partes.append(_plural(len(status.conflitos), "arquivo em conflito", "arquivos em conflito"))
    if status.modificados:
        partes.append(_plural(len(status.modificados), "modificado", "modificados"))
    if status.novos_adicionados:
        partes.append(
            _plural(len(status.novos_adicionados), "novo adicionado", "novos adicionados")
        )
    if status.apagados:
        partes.append(_plural(len(status.apagados), "apagado", "apagados"))
    if status.nao_rastreados:
        partes.append(_plural(len(status.nao_rastreados), "arquivo novo", "arquivos novos"))
    inicio = f"{projeto}, ramo {status.ramo}"
    corpo = ": " + ", ".join(partes) if partes else ": nada mudou desde o último commit"
    sincronia = []
    if status.a_frente:
        sincronia.append(_plural(status.a_frente, "commit não enviado", "commits não enviados"))
    if status.atras:
        sincronia.append(_plural(status.atras, "commit para baixar", "commits para baixar"))
    fim = ". " + " e ".join(sincronia).capitalize() if sincronia else ""
    return f"{inicio}{corpo}{fim}."


def status(pasta: Path, permitidos: Sequence[str]) -> StatusGit:
    execucao = _git(["status", "--porcelain=v1", "-b"], pasta, permitidos)
    _exigir_ok(execucao)
    return interpretar_status(execucao.saida)


@dataclass(frozen=True)
class Commit:
    hash: str
    autor: str
    quando: int  # timestamp
    assunto: str


def interpretar_log(texto: str) -> list[Commit]:
    commits = []
    for linha in texto.splitlines():
        partes = linha.split("\x1f")
        if len(partes) == 4 and partes[2].isdigit():
            commits.append(Commit(partes[0], partes[1], int(partes[2]), partes[3]))
    return commits


def ha_quanto_tempo(segundos: float) -> str:
    segundos = max(0, int(segundos))
    if segundos < 60:
        return "agora há pouco"
    for tamanho, singular, plural in (
        (86400 * 30, "mês", "meses"),
        (86400, "dia", "dias"),
        (3600, "hora", "horas"),
        (60, "minuto", "minutos"),
    ):
        if segundos >= tamanho:
            return f"há {_plural(segundos // tamanho, singular, plural)}"
    return "agora há pouco"


def historico(pasta: Path, permitidos: Sequence[str], quantidade: int = 5) -> list[Commit]:
    # O formato tem "%": vai como argumento livre (o git é .exe, nada o interpreta).
    execucao = rodar(
        ["git", "log", f"-n{int(quantidade)}"],
        pasta,
        permitidos,
        TIMEOUT_LEITURA_S,
        ["--pretty=format:%h%x1f%an%x1f%ct%x1f%s"],
    )
    if not execucao.ok and "does not have any commits" in execucao.saida:
        return []
    _exigir_ok(execucao)
    return interpretar_log(execucao.saida)


def frase_historico(commits: list[Commit], agora: float | None = None) -> str:
    agora = time.time() if agora is None else agora
    return " ".join(
        f"{c.assunto[:90]} ({c.autor}, {ha_quanto_tempo(agora - c.quando)})." for c in commits
    )


def mudancas(pasta: Path, permitidos: Sequence[str], maximo: int = 3000) -> str:
    """Resumo do que mudou (para explicar ou sugerir a mensagem de um commit)."""
    resumo = _git(["diff", "--stat", "HEAD"], pasta, permitidos)
    detalhe = _git(["diff", "--no-color", "-U2", "HEAD"], pasta, permitidos)
    novos = interpretar_status(_git(["status", "--porcelain=v1"], pasta, permitidos).saida)
    texto = resumo.saida.strip()
    if novos.nao_rastreados:
        nomes = [n for n in novos.nao_rastreados if not parece_segredo(n)][:15]
        texto += "\nArquivos novos (ainda fora do git): " + ", ".join(nomes)
    texto += "\n\n" + detalhe.saida
    return texto[:maximo]


def pull(pasta: Path, permitidos: Sequence[str]) -> Execucao:
    return _git(["pull", "--ff-only"], pasta, permitidos, TIMEOUT_REDE_S)


def frase_pull(execucao: Execucao) -> str:
    saida = execucao.saida
    if execucao.estourou_tempo:
        return "O git pull demorou demais e foi interrompido."
    if not execucao.ok:
        if "Not possible to fast-forward" in saida or "diverged" in saida:
            return (
                "Não deu para atualizar sozinho: o seu ramo e o do servidor têm commits "
                "diferentes. "
                "Isso precisa de um merge feito por você."
            )
        if "local changes" in saida or "would be overwritten" in saida:
            return "Não atualizei: há mudanças locais que seriam sobrescritas. Faça commit antes."
        if "no tracking information" in saida:
            return "Este ramo não está ligado a nenhum ramo no servidor."
        return "O git pull falhou."
    if "Already up to date" in saida or "Already up-to-date" in saida:
        return "Já estava tudo atualizado."
    if m := re.search(r"(\d+) files? changed", saida):
        return f"Atualizado: {_plural(int(m.group(1)), 'arquivo mudou', 'arquivos mudaram')}."
    return "Atualizado."


def validar_mensagem(mensagem: str) -> str:
    mensagem = " ".join(mensagem.split())
    if not 3 <= len(mensagem) <= 200:
        raise ValueError("mensagem de commit precisa ter entre 3 e 200 caracteres")
    if any(ord(c) < 32 for c in mensagem):
        raise ValueError("mensagem com caracteres de controle")
    return mensagem


def arquivos_novos_seguros(status_atual: StatusGit) -> tuple[list[str], list[str]]:
    """(arquivos novos que podem entrar, os que parecem segredo e ficam de fora)."""
    seguros = [n for n in status_atual.nao_rastreados if not parece_segredo(n)]
    barrados = [n for n in status_atual.nao_rastreados if parece_segredo(n)]
    return seguros, barrados


def commit(
    pasta: Path, permitidos: Sequence[str], mensagem: str, novos: Sequence[str] = ()
) -> Execucao:
    """`git add -- <novos>` (nomes do próprio git status) e `git commit -a -m <mensagem>`."""
    mensagem = validar_mensagem(mensagem)
    for nome in novos:
        if parece_segredo(nome):
            raise ValueError(f"arquivo com cara de segredo: {nome}")
    if novos:
        # Os nomes podem ter espaços e acentos: vão como argumentos livres, mas o
        # git é um .exe (não passa pelo cmd.exe) e o "--" impede que virem opções.
        adicionar = rodar(["git", "add"], pasta, permitidos, TIMEOUT_LEITURA_S, ["--", *novos])
        _exigir_ok(adicionar)
    return rodar(["git", "commit", "-a"], pasta, permitidos, TIMEOUT_LEITURA_S, ["-m", mensagem])


class ErroGit(Exception):
    pass


def _git(
    argumentos: list[str],
    pasta: Path,
    permitidos: Sequence[str],
    timeout: float = TIMEOUT_LEITURA_S,
) -> Execucao:
    return rodar(["git", *argumentos], pasta, permitidos, timeout)


def _exigir_ok(execucao: Execucao) -> None:
    if execucao.ok:
        return
    if "not a git repository" in execucao.saida:
        raise ErroGit("Este projeto não usa git.")
    raise ErroGit("O git deu erro.")
