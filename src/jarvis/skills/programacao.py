"""Programação: abrir projetos, git, tarefas do projeto e escrever código.

Regras (nível A, combinado com o usuário):
- o Jarvis escreve código em arquivos e abre no VS Code; quem roda é você.
  Ele NUNCA executa o código que escreveu nem um comando livre;
- comandos só do git (lista fixa, sem push) e das tarefas que o próprio
  projeto declara (scripts do package.json, pytest, ruff);
- pull, commit e tarefas com cara de perigo pedem confirmação;
- arquivos com cara de segredo (.env, chaves) nunca são lidos nem commitados.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import re
from typing import Annotated, Literal

from pydantic import Field

from jarvis import winapi
from jarvis.dev import arquivos, git
from jarvis.dev.executor import (
    ProgramaAusente,
    ProgramaNaoPermitido,
    abrir_em_terminal,
    primeiro_erro,
    resumir_saida,
    rodar,
)
from jarvis.dev.projetos import Projeto
from jarvis.dev.servico import abrir_no_editor, abrir_no_explorer, abrir_terminal
from jarvis.dev.tarefas import descrever_tarefas, detectar_tarefas, escolher_tarefa
from jarvis.skills.base import Risco, SkillContext, SkillResult, skill

log = logging.getLogger(__name__)

NomeProjeto = Annotated[
    str | None,
    Field(
        description="Nome do projeto como o usuário falou. Omita para usar o projeto atual.",
        max_length=80,
    ),
]
NomeObrigatorio = Annotated[
    str, Field(description="Nome do projeto como o usuário falou.", min_length=1, max_length=80)
]
CaminhoArquivo = Annotated[
    str,
    Field(
        description="Caminho relativo com extensão, ex.: calculadora.py ou src/utils/datas.ts.",
        min_length=1,
        max_length=200,
    ),
]


class _SemProjeto(Exception):
    def __init__(self, resultado: SkillResult) -> None:
        self.resultado = resultado


def _projeto(ctx: SkillContext, nome: str | None) -> Projeto:
    if ctx.dev is None:
        raise _SemProjeto(SkillResult(False, "A parte de programação não está disponível."))
    projeto = ctx.dev.resolver(nome)
    if projeto is not None:
        return projeto
    if nome:
        raise _SemProjeto(SkillResult(False, f"Não encontrei nenhum projeto chamado {nome}."))
    raise _SemProjeto(
        SkillResult(False, "Preciso do nome do projeto: ainda não sei em qual você está.")
    )


def _permitidos(ctx: SkillContext) -> list[str]:
    return ctx.config.programacao.programas_permitidos


def _protegido(funcao):
    """Erros esperados (sem projeto, sem git, programa fora da lista) viram frase curta."""

    def envolver(*args, **kwargs):
        try:
            return funcao(*args, **kwargs)
        except _SemProjeto as erro:
            return erro.resultado
        except git.ErroGit as erro:
            return SkillResult(False, str(erro))
        except ProgramaNaoPermitido as erro:
            return SkillResult(False, f"O programa {erro} não está na lista permitida do config.")
        except ProgramaAusente as erro:
            return SkillResult(False, f"O programa {erro} não está instalado neste computador.")

    async def envolver_async(*args, **kwargs):
        try:
            return await funcao(*args, **kwargs)
        except _SemProjeto as erro:
            return erro.resultado
        except git.ErroGit as erro:
            return SkillResult(False, str(erro))
        except ProgramaNaoPermitido as erro:
            return SkillResult(False, f"O programa {erro} não está na lista permitida do config.")
        except ProgramaAusente as erro:
            return SkillResult(False, f"O programa {erro} não está instalado neste computador.")

    escolhida = envolver_async if inspect.iscoroutinefunction(funcao) else envolver
    escolhida.__name__ = funcao.__name__
    escolhida.__qualname__ = funcao.__qualname__
    escolhida.__doc__ = funcao.__doc__
    escolhida.__module__ = funcao.__module__
    escolhida.__annotations__ = funcao.__annotations__
    escolhida.__wrapped__ = funcao  # inspect.signature segue até a original
    return escolhida


async def _confirmar(ctx: SkillContext, pergunta: str) -> bool:
    return ctx.confirmar is not None and await ctx.confirmar(pergunta)


# --------------------------------------------------------------- projetos


@skill("listar_projetos")
@_protegido
def listar_projetos(ctx: SkillContext) -> SkillResult:
    """Lista os projetos de programação encontrados no computador."""
    if ctx.dev is None:
        return SkillResult(False, "A parte de programação não está disponível.")
    projetos = ctx.dev.projetos(forcar=True)
    if not projetos:
        return SkillResult(True, "Não encontrei nenhum projeto nas pastas configuradas.")
    nomes = [p.rotulo for p in projetos][:30]
    return SkillResult(True, f"Encontrei {len(projetos)} projetos", {"projetos": nomes})


@skill("abrir_projeto")
@_protegido
def abrir_projeto(
    ctx: SkillContext,
    nome: NomeObrigatorio,
    onde: Annotated[
        Literal["vscode", "pasta", "terminal"],
        Field(description="vscode (padrão), pasta (Explorador de Arquivos) ou terminal."),
    ] = "vscode",
) -> SkillResult:
    """Abre um projeto de programação no VS Code, no Explorador ou num terminal."""
    projeto = _projeto(ctx, nome)
    try:
        if onde == "pasta":
            abrir_no_explorer(projeto.caminho)
        elif onde == "terminal":
            abrir_terminal(projeto.caminho)
        else:
            abrir_no_editor(projeto.caminho)
    except FileNotFoundError:
        return SkillResult(False, "Não encontrei o VS Code instalado.")
    lugar = {"vscode": "no VS Code", "pasta": "no Explorador", "terminal": "no terminal"}[onde]
    return SkillResult(True, f"{projeto.rotulo} aberto {lugar}", {"projeto": projeto.rotulo})


# --------------------------------------------------------------- git


@skill("status_git")
@_protegido
def status_git(ctx: SkillContext, projeto: NomeProjeto = None) -> SkillResult:
    """Diz o que mudou no projeto desde o último commit (git status)."""
    alvo = _projeto(ctx, projeto)
    status = git.status(alvo.caminho, _permitidos(ctx))
    dados = {
        "modificados": status.modificados[:15],
        "novos": status.nao_rastreados[:15],
        "apagados": status.apagados[:15],
    }
    return SkillResult(True, git.frase_status(status, alvo.rotulo), dados)


@skill("historico_git")
@_protegido
def historico_git(
    ctx: SkillContext,
    projeto: NomeProjeto = None,
    quantidade: Annotated[int, Field(ge=1, le=10)] = 5,
) -> SkillResult:
    """Mostra os últimos commits do projeto (git log)."""
    alvo = _projeto(ctx, projeto)
    commits = git.historico(alvo.caminho, _permitidos(ctx), quantidade)
    if not commits:
        return SkillResult(True, f"O {alvo.rotulo} ainda não tem commits.")
    return SkillResult(True, f"Últimos commits do {alvo.rotulo}: {git.frase_historico(commits)}")


@skill("mudancas_git")
@_protegido
def mudancas_git(ctx: SkillContext, projeto: NomeProjeto = None) -> SkillResult:
    """Traz o diff resumido do projeto (para explicar mudanças ou sugerir mensagem de commit)."""
    alvo = _projeto(ctx, projeto)
    texto = git.mudancas(alvo.caminho, _permitidos(ctx))
    if not texto.strip():
        return SkillResult(True, f"Não há mudanças no {alvo.rotulo}.")
    return SkillResult(True, f"Mudanças do {alvo.rotulo} no campo diff.", {"diff": texto})


@skill("atualizar_git", risco=Risco.MEDIO)
@_protegido
async def atualizar_git(ctx: SkillContext, projeto: NomeProjeto = None) -> SkillResult:
    """Baixa as atualizações do repositório (git pull sem merge). Pede confirmação."""
    alvo = _projeto(ctx, projeto)
    if not await _confirmar(ctx, f"Baixar as atualizações do {alvo.rotulo} com git pull?"):
        return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    execucao = await asyncio.to_thread(git.pull, alvo.caminho, _permitidos(ctx))
    return SkillResult(execucao.ok, git.frase_pull(execucao))


@skill("fazer_commit", risco=Risco.MEDIO)
@_protegido
async def fazer_commit(
    ctx: SkillContext,
    mensagem: Annotated[
        str, Field(min_length=3, max_length=200, description="Mensagem do commit.")
    ],
    projeto: NomeProjeto = None,
    incluir_novos: Annotated[
        bool, Field(description="Incluir arquivos novos, ainda fora do git.")
    ] = False,
) -> SkillResult:
    """Faz commit local (nunca envia ao GitHub; pede confirmação). Chame mudancas_git antes."""
    alvo = _projeto(ctx, projeto)
    permitidos = _permitidos(ctx)
    try:
        mensagem = git.validar_mensagem(mensagem)
    except ValueError:
        return SkillResult(False, "A mensagem do commit é inválida.")
    status = await asyncio.to_thread(git.status, alvo.caminho, permitidos)
    novos, barrados = git.arquivos_novos_seguros(status) if incluir_novos else ([], [])
    total = status.rastreados_alterados + len(novos)
    if status.conflitos:
        return SkillResult(False, "Há arquivos em conflito; resolva antes do commit.")
    if total == 0:
        extra = " Há arquivos novos fora do git." if status.nao_rastreados else ""
        return SkillResult(False, f"Não há mudanças para o commit no {alvo.rotulo}.{extra}")
    pergunta = (
        f"Fazer commit de {total} arquivo{'s' if total != 1 else ''} no {alvo.rotulo} "
        f"com a mensagem: {mensagem}?"
    )
    if not await _confirmar(ctx, pergunta):
        return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    execucao = await asyncio.to_thread(git.commit, alvo.caminho, permitidos, mensagem, novos)
    if not execucao.ok:
        return SkillResult(
            False, "O git não aceitou o commit.", {"saida": resumir_saida(execucao.saida, 600)}
        )
    hash_ = re.search(r"\[[^\]\s]+ (?:\(root-commit\) )?([0-9a-f]{7,})\]", execucao.saida)
    mensagem_final = f"Commit feito no {alvo.rotulo}, sem enviar para o GitHub"
    if status.nao_rastreados and not incluir_novos:
        mensagem_final += f". {len(status.nao_rastreados)} arquivos novos ficaram de fora"
    if barrados:
        mensagem_final += f". Deixei de fora {len(barrados)} arquivos com cara de senha ou chave"
    return SkillResult(True, mensagem_final, {"hash": hash_.group(1) if hash_ else None})


# --------------------------------------------------------------- tarefas


@skill("listar_tarefas")
@_protegido
def listar_tarefas(ctx: SkillContext, projeto: NomeProjeto = None) -> SkillResult:
    """Lista as tarefas que o projeto sabe rodar (testes, build, servidor...)."""
    alvo = _projeto(ctx, projeto)
    tarefas = detectar_tarefas(alvo.caminho)
    if not tarefas:
        subprojetos = [p.nome for p in ctx.dev.projetos() if p.pai == alvo.nome]
        if subprojetos:
            return SkillResult(
                True,
                f"O {alvo.rotulo} não tem tarefas na raiz, mas tem os subprojetos "
                f"{', '.join(subprojetos)}.",
            )
        return SkillResult(True, f"Não achei tarefas no {alvo.rotulo}.")
    detalhes = {t.nome: t.detalhe for t in tarefas[:20]}
    return SkillResult(
        True, f"Tarefas do {alvo.rotulo}: {descrever_tarefas(tarefas)}", {"detalhes": detalhes}
    )


@skill("rodar_tarefa", risco=Risco.MEDIO)
@_protegido
async def rodar_tarefa(
    ctx: SkillContext,
    tarefa: Annotated[
        str,
        Field(
            description="Nome da tarefa (ex.: test, build, dev, lint).", min_length=1, max_length=60
        ),
    ],
    projeto: NomeProjeto = None,
) -> SkillResult:
    """Roda uma tarefa do projeto (testes, build, lint) e resume; servidor abre num terminal."""
    alvo = _projeto(ctx, projeto)
    tarefas = detectar_tarefas(alvo.caminho)
    escolhida = escolher_tarefa(tarefa, tarefas)
    if escolhida is None:
        disponiveis = descrever_tarefas(tarefas) or "nenhuma"
        return SkillResult(False, f"O {alvo.rotulo} não tem a tarefa {tarefa}. Tem: {disponiveis}.")
    if escolhida.arriscada:
        pergunta = (
            f"A tarefa {escolhida.nome} do {alvo.rotulo} parece mexer em algo importante "
            f"({escolhida.detalhe[:60]}). Rodar mesmo assim?"
        )
        if not await _confirmar(ctx, pergunta):
            return SkillResult(False, "Ação cancelada: o usuário não confirmou.")
    permitidos = _permitidos(ctx)
    if escolhida.servidor:
        await asyncio.to_thread(
            abrir_em_terminal,
            escolhida.comando,
            alvo.caminho,
            permitidos,
            f"{alvo.nome} {escolhida.nome}",
        )
        return SkillResult(
            True,
            f"Abri um terminal rodando {escolhida.nome} no {alvo.rotulo}. Para parar, Ctrl+C nele.",
        )
    limite = ctx.config.programacao.timeout_tarefa_s
    execucao = await asyncio.to_thread(rodar, escolhida.comando, alvo.caminho, permitidos, limite)
    segundos = round(execucao.segundos)
    duracao = f"{segundos} segundo{'s' if segundos != 1 else ''}"
    dados = {"saida": resumir_saida(execucao.saida)}
    if execucao.estourou_tempo:
        return SkillResult(
            False, f"A tarefa {escolhida.nome} passou de {limite} segundos e parei.", dados
        )
    if execucao.ok:
        return SkillResult(True, f"A tarefa {escolhida.nome} terminou bem em {duracao}.", dados)
    mensagem = f"A tarefa {escolhida.nome} falhou em {duracao}"
    if erro := primeiro_erro(execucao.saida):
        mensagem += f". Primeiro erro: {erro}"
    return SkillResult(False, mensagem, dados)


# --------------------------------------------------------------- código


@skill("criar_arquivo_codigo")
@_protegido
def criar_arquivo_codigo(
    ctx: SkillContext,
    caminho: CaminhoArquivo,
    conteudo: Annotated[str, Field(description="O código completo do arquivo.", max_length=60000)],
    projeto: Annotated[
        str | None,
        Field(
            description="Projeto onde criar. Omita para criar na pasta de rascunhos.", max_length=80
        ),
    ] = None,
) -> SkillResult:
    """Escreve um arquivo de código novo e abre no VS Code. Não roda e nunca sobrescreve."""
    cfg = ctx.config.programacao
    if projeto:
        base = _projeto(ctx, projeto).caminho
    elif ctx.dev is not None:
        base = ctx.dev.rascunhos
    else:
        return SkillResult(False, "A parte de programação não está disponível.")
    try:
        alvo = arquivos.caminho_para_criar(
            base, caminho, cfg.extensoes_codigo, sobrescrever_com_numero=not projeto
        )
        arquivos.criar_arquivo(alvo, conteudo)
    except FileExistsError:
        return SkillResult(False, f"Já existe {caminho} nesse projeto; não sobrescrevo arquivos.")
    except ValueError as erro:
        return SkillResult(False, f"Não criei o arquivo: {erro}.")
    relativo = alvo.relative_to(base.resolve()).as_posix()
    onde = f"no projeto {projeto}" if projeto else "na pasta de rascunhos"
    try:
        abrir_no_editor(alvo)
        aberto = " e abri no VS Code"
    except FileNotFoundError:
        aberto = ""
    return SkillResult(
        True,
        f"Criei {relativo} {onde}{aberto}. Não rodei nada.",
        {"arquivo": str(alvo), "linhas": conteudo.count("\n") + 1},
    )


def _arquivo_do_projeto(ctx: SkillContext, caminho: str, projeto: str | None):
    alvo = _projeto(ctx, projeto)
    texto = caminho.strip().replace("\\", "/")
    if "/" not in texto and not (alvo.caminho / texto).exists():
        achados = arquivos.procurar_arquivo(alvo.caminho, texto)
        if len(achados) > 1:
            return (
                alvo,
                None,
                SkillResult(
                    False, f"Há {len(achados)} arquivos {texto}: {', '.join(achados)}. Qual deles?"
                ),
            )
        if achados:
            texto = achados[0]
    return alvo, texto, None


@skill("ler_arquivo_projeto")
@_protegido
def ler_arquivo_projeto(
    ctx: SkillContext, caminho: CaminhoArquivo, projeto: NomeProjeto = None
) -> SkillResult:
    """Lê um arquivo do projeto para explicar, revisar ou usar de base (envia o texto à API)."""
    alvo, texto, problema = _arquivo_do_projeto(ctx, caminho, projeto)
    if problema:
        return problema
    try:
        _, conteudo, cortado = arquivos.ler_arquivo(alvo.caminho, texto)
    except FileNotFoundError:
        return SkillResult(False, f"Não achei {caminho} no {alvo.rotulo}.")
    except ValueError as erro:
        return SkillResult(False, f"Não li o arquivo: {erro}.")
    aviso = " (só o começo: o arquivo é grande)" if cortado else ""
    return SkillResult(True, f"Conteúdo de {texto}{aviso}.", {"conteudo": conteudo})


@skill("abrir_arquivo_projeto")
@_protegido
def abrir_arquivo_projeto(
    ctx: SkillContext, caminho: CaminhoArquivo, projeto: NomeProjeto = None
) -> SkillResult:
    """Abre um arquivo do projeto no VS Code."""
    alvo, texto, problema = _arquivo_do_projeto(ctx, caminho, projeto)
    if problema:
        return problema
    try:
        relativo = arquivos.validar_relativo(texto)
    except ValueError as erro:
        return SkillResult(False, f"Caminho inválido: {erro}.")
    arquivo = (alvo.caminho / relativo).resolve()
    if not arquivo.is_relative_to(alvo.caminho.resolve()) or not arquivo.is_file():
        return SkillResult(False, f"Não achei {caminho} no {alvo.rotulo}.")
    try:
        abrir_no_editor(arquivo)
    except FileNotFoundError:
        return SkillResult(False, "Não encontrei o VS Code instalado.")
    return SkillResult(True, f"{texto} aberto no VS Code")


@skill(
    "ler_area_transferencia",
    risco=Risco.MEDIO,
    requer_confirmacao=True,
    pergunta_confirmacao="Vou enviar o texto que está copiado para a API analisar. Confirma?",
)
def ler_area_transferencia(ctx: SkillContext) -> SkillResult:
    """Lê o texto copiado (Ctrl+C), ex.: um erro, para explicar ou corrigir. Pede confirmação."""
    try:
        texto = winapi.ler_area_transferencia()
    except OSError:
        return SkillResult(False, "Não consegui ler a área de transferência agora.")
    if not texto.strip():
        return SkillResult(False, "Não há texto copiado.")
    cortado = len(texto) > 6000
    return SkillResult(
        True,
        "Texto copiado no campo texto" + (" (só o começo)" if cortado else "") + ".",
        {"texto": texto[:6000]},
    )
