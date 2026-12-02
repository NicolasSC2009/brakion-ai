"""Spike CODE no servidor: workspaces, arquivos, propostas da IA, agente e terminal.

O agente do CODE é o MESMO cérebro (Assistente, canal "code") com um registro de
ferramentas próprio:
- ler / listar / buscar: só dentro do projeto aberto; arquivos de segredo nunca são lidos;
- propor_alteracao / criar_arquivo: o "programador" (modelo de código) escreve, mas o
  resultado vira uma PROPOSTA. Nada é gravado até você aceitar no diff. No modo
  Consulta, nem proposta é feita;
- git e tarefas do projeto: as skills que já existiam (lista fechada de programas,
  confirmação nas arriscadas), apontando para o projeto aberto.

O terminal é seu: o que você digita vai para um PowerShell/CMD de verdade, na pasta do
projeto. O agente NÃO digita no terminal.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import threading
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from jarvis.api.workspace import CaminhoInvalido, Conflito, Workspace
from jarvis.config import RAIZ_PROJETO
from jarvis.dev.contexto import arvore, montar_contexto
from jarvis.dev.git import parece_segredo
from jarvis.dev.projetos import Projeto
from jarvis.skills.base import Risco, SkillContext, SkillResult, skill
from jarvis.skills.registry import REGISTRO, SkillRegistry

log = logging.getLogger(__name__)

PASTA_BACKUPS = RAIZ_PROJETO / "data" / "backups"
MODOS = ("consulta", "assistido")
MAX_ANEXOS_CHARS = 10_000
MAX_LEITURA_IA = 12_000


@dataclass
class ContextoCode:
    """O que o agente sabe do momento: projeto aberto, modo e arquivos anexados."""

    workspace: Workspace
    modo: str = "assistido"
    anexos: list[str] = field(default_factory=list)
    arquivo_aberto: str | None = None


def _code(ctx: SkillContext) -> ContextoCode:
    if ctx.code is None:
        raise RuntimeError("nenhum projeto aberto no Spike CODE")
    return ctx.code


# ================================================================ ferramentas do agente

REGISTRO_CODE = SkillRegistry()
Caminho = Annotated[
    str, Field(description="Caminho relativo ao projeto.", min_length=1, max_length=300)
]


@skill("ler_arquivo", registro=REGISTRO_CODE)
def ler_arquivo(ctx: SkillContext, caminho: Caminho) -> SkillResult:
    """Lê um arquivo do projeto aberto."""
    code = _code(ctx)
    if parece_segredo(caminho):
        return SkillResult(False, "Esse arquivo parece guardar senhas ou chaves; não leio.")
    try:
        lido = code.workspace.ler(caminho)
    except (FileNotFoundError, CaminhoInvalido) as erro:
        return SkillResult(False, f"Não li {caminho}: {erro}")
    if lido["conteudo"] is None:
        return SkillResult(False, f"Não li {caminho}: {lido['motivo']}")
    conteudo = lido["conteudo"]
    cortado = len(conteudo) > MAX_LEITURA_IA
    return SkillResult(
        True,
        f"Conteúdo de {lido['caminho']}" + (" (só o começo: arquivo grande)" if cortado else ""),
        {"conteudo": conteudo[:MAX_LEITURA_IA]},
    )


@skill("listar_arquivos", registro=REGISTRO_CODE)
def listar_arquivos(
    ctx: SkillContext,
    pasta: Annotated[str, Field(description="Pasta relativa; vazio = raiz.", max_length=300)] = "",
) -> SkillResult:
    """Lista arquivos e pastas de uma pasta do projeto."""
    code = _code(ctx)
    try:
        itens = code.workspace.listar(pasta)
    except (FileNotFoundError, CaminhoInvalido) as erro:
        return SkillResult(False, f"Não listei {pasta or 'a raiz'}: {erro}")
    nomes = [i.caminho + ("/" if i.tipo == "pasta" else "") for i in itens if not i.pesada][:200]
    return SkillResult(True, f"{len(nomes)} itens", {"itens": nomes})


@skill("buscar_no_codigo", registro=REGISTRO_CODE)
def buscar_no_codigo(
    ctx: SkillContext,
    texto: Annotated[str, Field(description="Trecho a procurar.", min_length=2, max_length=200)],
) -> SkillResult:
    """Procura um trecho de texto nos arquivos do projeto (linhas que contêm o trecho)."""
    achados = _code(ctx).workspace.buscar_texto(texto)
    achados = [a for a in achados if not parece_segredo(a["caminho"])]
    if not achados:
        return SkillResult(True, f"Nada encontrado para {texto}.")
    return SkillResult(True, f"{len(achados)} ocorrências", {"ocorrencias": achados})


async def _gerar_proposta(ctx: SkillContext, caminho: str, pedido: str, novo_arquivo: bool):
    code = _code(ctx)
    if code.modo == "consulta":
        return SkillResult(False, "Modo Consulta: só analiso e respondo, sem propor alterações.")
    if parece_segredo(caminho):
        return SkillResult(False, "Não mexo em arquivos de senhas ou chaves.")
    ws = code.workspace
    try:
        alvo = ws.resolver(caminho, deve_existir=False)
    except CaminhoInvalido as erro:
        return SkillResult(False, f"Caminho inválido: {erro}")
    if novo_arquivo and alvo.exists():
        return SkillResult(False, f"{caminho} já existe; use propor_alteracao.")
    if not novo_arquivo and not alvo.is_file():
        return SkillResult(False, f"{caminho} não existe; use criar_arquivo.")
    relativo = ws.relativo(alvo)
    contexto = await asyncio.to_thread(
        montar_contexto, ws.raiz, ws.nome, relativo, pedido, 6000, not novo_arquivo
    )
    programador = ctx.dev.programador(ctx.config)
    from jarvis.brain.llm import LLMErro

    try:
        if novo_arquivo:
            resposta = await programador.escrever(pedido, contexto, relativo, False)
        else:
            lido = ws.ler(relativo)
            if lido["conteudo"] is None:
                return SkillResult(False, f"Não altero {relativo}: {lido['motivo']}")
            resposta = await programador.alterar(relativo, lido["conteudo"], pedido, contexto)
    except LLMErro:
        return SkillResult(False, "Os modelos de programação não responderam agora.")
    arquivos = [(c, t) for c, t in resposta.arquivos if c.replace("\\", "/") == relativo]
    arquivos = arquivos or resposta.arquivos[:1]
    if not arquivos:
        return SkillResult(False, "O modelo não devolveu o arquivo. Tente pedir de novo.")
    novo = arquivos[0][1]
    if not novo_arquivo and novo.strip() == ws.ler(relativo)["conteudo"].strip():
        return SkillResult(True, "O modelo não viu nada para mudar nesse arquivo.")
    proposta = ws.propor(relativo, novo, resposta.resumo or pedido)
    return SkillResult(
        True,
        f"Proposta #{proposta.id} para {relativo} pronta para revisão no diff "
        "(nada foi gravado ainda).",
        {"proposta": proposta.id, "resumo": resposta.resumo},
    )


@skill("propor_alteracao", registro=REGISTRO_CODE, risco=Risco.MEDIO)
async def propor_alteracao(
    ctx: SkillContext,
    caminho: Caminho,
    pedido: Annotated[
        str, Field(description="O que mudar, com detalhes.", min_length=3, max_length=3000)
    ],
) -> SkillResult:
    """Prepara uma alteração num arquivo existente. Vira proposta: o usuário revisa e aceita."""
    return await _gerar_proposta(ctx, caminho, pedido, novo_arquivo=False)


@skill("criar_arquivo", registro=REGISTRO_CODE, risco=Risco.MEDIO)
async def criar_arquivo(
    ctx: SkillContext,
    caminho: Caminho,
    pedido: Annotated[
        str, Field(description="O que o arquivo deve conter.", min_length=3, max_length=3000)
    ],
) -> SkillResult:
    """Prepara um arquivo novo. Vira proposta: só é criado se o usuário aceitar."""
    return await _gerar_proposta(ctx, caminho, pedido, novo_arquivo=True)


# Skills do Jarvis que também valem no CODE (agem no "projeto atual" = o workspace).
SKILLS_DO_JARVIS = (
    "status_git", "historico_git", "mudancas_git", "fazer_commit", "listar_tarefas", "rodar_tarefa",
)  # fmt: skip


def registro_code() -> SkillRegistry:
    """O registro do CODE com as skills do Jarvis (copiadas depois de descobertas)."""
    for nome in SKILLS_DO_JARVIS:
        existente = REGISTRO.obter(nome)
        if existente is not None and REGISTRO_CODE.obter(nome) is None:
            REGISTRO_CODE.registrar(existente)
    return REGISTRO_CODE


def contexto_para_prompt(code: ContextoCode) -> str:
    """Texto acrescentado ao prompt do agente a cada pergunta."""
    ws = code.workspace
    arquivos = arvore(ws.raiz)[:80]
    modo = (
        "Consulta: você só analisa e responde; não propõe alterações."
        if code.modo == "consulta"
        else "Assistido: para mudar código, use propor_alteracao ou criar_arquivo; o usuário "
        "revisa o diff e decide. Você nunca grava nada direto."
    )
    partes = [
        "Você está no Spike CODE, o ambiente de programação do Spike.AI.",
        f"Projeto aberto: {ws.nome} ({ws.raiz}). Modo: {modo}",
        "- Leia os arquivos antes de opinar sobre eles (ler_arquivo, buscar_no_codigo).",
        "- Depois de propor, diga em uma ou duas frases o que preparou e que está esperando a "
        "revisão no diff. Nunca diga que alterou ou criou algo: só propôs.",
        "- Comandos: só as tarefas do projeto (rodar_tarefa) e o git das ferramentas. Para "
        "qualquer outro comando, sugira que o usuário rode no terminal do Spike CODE.",
        "Arquivos do projeto (parcial):\n" + "\n".join(arquivos),
    ]
    if code.arquivo_aberto:
        partes.append(f"Arquivo aberto no editor agora: {code.arquivo_aberto}")
    usados = 0
    for caminho in code.anexos:
        if parece_segredo(caminho):
            continue
        try:
            lido = ws.ler(caminho)
        except (FileNotFoundError, CaminhoInvalido):
            continue
        if lido["conteudo"] is None:
            continue
        trecho = lido["conteudo"][: max(0, MAX_ANEXOS_CHARS - usados)]
        if not trecho:
            break
        usados += len(trecho)
        partes.append(f"--- {lido['caminho']} (anexado pelo usuário) ---\n{trecho}")
    return "\n\n".join(partes)


# ================================================================ rotas HTTP


class AbrirWorkspace(BaseModel):
    caminho: str = Field(min_length=3, max_length=500)


class SalvarArquivo(BaseModel):
    caminho: str = Field(min_length=1, max_length=500)
    conteudo: str = Field(max_length=5_000_000)
    versao: str | None = None


class CriarItem(BaseModel):
    caminho: str = Field(min_length=1, max_length=500)
    tipo: str = Field(pattern="^(arquivo|pasta)$")


class Renomear(BaseModel):
    de: str = Field(min_length=1, max_length=500)
    para: str = Field(min_length=1, max_length=500)


class Workspaces:
    """Projetos abertos nesta execução do servidor (por id curto)."""

    def __init__(self, lixeira=None) -> None:
        self._por_id: dict[str, Workspace] = {}
        self._lixeira = lixeira

    def abrir(self, caminho: str) -> tuple[str, Workspace]:
        ws = Workspace(caminho, PASTA_BACKUPS, self._lixeira)
        id_ = hashlib.sha256(str(ws.raiz).lower().encode()).hexdigest()[:12]
        self._por_id.setdefault(id_, ws)
        return id_, self._por_id[id_]

    def obter(self, id_: str) -> Workspace:
        ws = self._por_id.get(id_)
        if ws is None:
            raise HTTPException(404, "projeto não aberto (abra a pasta de novo)")
        return ws


def _erro_arquivo(erro: Exception) -> HTTPException:
    if isinstance(erro, FileNotFoundError):
        return HTTPException(404, f"não encontrado: {erro}")
    if isinstance(erro, FileExistsError):
        return HTTPException(409, f"já existe: {erro}")
    if isinstance(erro, Conflito):
        return HTTPException(409, "o arquivo mudou no disco depois de aberto")
    return HTTPException(400, str(erro))


def criar_rotas(estado: Any, dependencias: list) -> APIRouter:
    rotas = APIRouter(prefix="/api/code", dependencies=dependencias)
    workspaces: Workspaces = estado.workspaces

    @rotas.get("/projetos")
    def projetos() -> list[dict]:
        if estado.dev is None:
            return []
        return [{"nome": p.rotulo, "caminho": str(p.caminho)} for p in estado.dev.projetos()]

    @rotas.get("/shells")
    def shells() -> list[dict]:
        candidatos = [
            ("powershell", "Windows PowerShell"),
            ("pwsh", "PowerShell 7"),
            ("cmd", "Prompt de Comando"),
        ]
        return [{"id": id_, "nome": nome} for id_, nome in candidatos if shutil.which(id_)]

    @rotas.post("/workspaces")
    def abrir(corpo: AbrirWorkspace) -> dict:
        try:
            id_, ws = workspaces.abrir(corpo.caminho)
        except CaminhoInvalido as erro:
            raise HTTPException(400, str(erro)) from erro
        return {"id": id_, "nome": ws.nome, "raiz": str(ws.raiz)}

    @rotas.get("/{ws_id}/arvore")
    def listar(ws_id: str, caminho: str = "") -> list[dict]:
        try:
            return [i.__dict__ for i in workspaces.obter(ws_id).listar(caminho)]
        except (OSError, CaminhoInvalido) as erro:
            raise _erro_arquivo(erro) from erro

    @rotas.get("/{ws_id}/arquivo")
    def ler(ws_id: str, caminho: str) -> dict:
        try:
            return workspaces.obter(ws_id).ler(caminho)
        except (OSError, CaminhoInvalido) as erro:
            raise _erro_arquivo(erro) from erro

    @rotas.put("/{ws_id}/arquivo")
    def salvar(ws_id: str, corpo: SalvarArquivo) -> dict:
        try:
            versao = workspaces.obter(ws_id).salvar(corpo.caminho, corpo.conteudo, corpo.versao)
        except (OSError, CaminhoInvalido, Conflito) as erro:
            raise _erro_arquivo(erro) from erro
        return {"versao": versao}

    @rotas.post("/{ws_id}/criar", status_code=201)
    def criar(ws_id: str, corpo: CriarItem) -> dict:
        try:
            return workspaces.obter(ws_id).criar(corpo.caminho, corpo.tipo).__dict__
        except (OSError, CaminhoInvalido) as erro:
            raise _erro_arquivo(erro) from erro

    @rotas.post("/{ws_id}/renomear")
    def renomear(ws_id: str, corpo: Renomear) -> dict:
        try:
            return workspaces.obter(ws_id).renomear(corpo.de, corpo.para).__dict__
        except (OSError, CaminhoInvalido) as erro:
            raise _erro_arquivo(erro) from erro

    @rotas.delete("/{ws_id}/arquivo", status_code=204)
    def excluir(ws_id: str, caminho: str) -> None:
        try:
            workspaces.obter(ws_id).excluir(caminho)
        except (OSError, CaminhoInvalido, RuntimeError) as erro:
            raise _erro_arquivo(erro) from erro

    @rotas.get("/{ws_id}/buscar")
    def buscar(ws_id: str, q: str, modo: str = "nome") -> list:
        ws = workspaces.obter(ws_id)
        return ws.buscar_texto(q) if modo == "texto" else ws.buscar_nomes(q)

    @rotas.get("/{ws_id}/propostas")
    def propostas(ws_id: str) -> list[dict]:
        return [p.para_json() for p in workspaces.obter(ws_id).propostas()]

    @rotas.post("/{ws_id}/propostas/{id_}/{acao}")
    def decidir(ws_id: str, id_: int, acao: str) -> dict:
        ws = workspaces.obter(ws_id)
        try:
            if acao == "aceitar":
                return ws.aceitar(id_).para_json()
            if acao == "rejeitar":
                return ws.rejeitar(id_).para_json()
        except KeyError as erro:
            raise HTTPException(404, "proposta não encontrada") from erro
        raise HTTPException(400, "ação inválida")

    @rotas.get("/{ws_id}/conversas")
    def conversas(ws_id: str) -> list[dict]:
        ws = workspaces.obter(ws_id)
        return [
            c.para_json()
            for c in estado.armazem.listar_conversas(tipo="code", workspace=str(ws.raiz))
        ]

    return rotas


# ================================================================ terminal


def criar_terminal(estado: Any, app: Any, token_ok) -> None:
    """WebSocket /ws/terminal: um shell de verdade na pasta do projeto, para VOCÊ usar."""

    @app.websocket("/ws/terminal")
    async def terminal(ws: WebSocket) -> None:
        host = (ws.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in estado.hosts_permitidos:
            await ws.close(code=4403)
            return
        await ws.accept()
        try:
            primeira = json.loads(await asyncio.wait_for(ws.receive_text(), 5))
        except (TimeoutError, ValueError, WebSocketDisconnect):
            await ws.close(code=4401)
            return
        if primeira.get("tipo") != "autenticar" or not token_ok(primeira.get("token")):
            await ws.close(code=4401)
            return
        try:
            area = estado.workspaces.obter(str(primeira.get("workspace", "")))
        except HTTPException:
            await ws.close(code=4404)
            return
        shell = primeira.get("shell", "powershell")
        if shell not in ("powershell", "pwsh", "cmd") or not shutil.which(shell):
            shell = "powershell"
        colunas = int(primeira.get("cols", 100))
        linhas = int(primeira.get("rows", 24))

        from winpty import PtyProcess

        argv = [shutil.which(shell)] + (["-NoLogo"] if shell != "cmd" else [])
        processo = PtyProcess.spawn(argv, cwd=str(area.raiz), dimensions=(linhas, colunas))
        loop = asyncio.get_running_loop()
        fila: asyncio.Queue[str | None] = asyncio.Queue()

        def ler_saida() -> None:
            while True:
                try:
                    dados = processo.read(4096)
                except EOFError:
                    break
                except Exception:
                    break
                if dados:
                    loop.call_soon_threadsafe(fila.put_nowait, dados)
            loop.call_soon_threadsafe(fila.put_nowait, None)

        threading.Thread(target=ler_saida, daemon=True, name="terminal").start()
        await ws.send_text(json.dumps({"tipo": "pronto", "shell": shell, "pasta": str(area.raiz)}))

        async def enviar_saida() -> None:
            while (dados := await fila.get()) is not None:
                await ws.send_text(json.dumps({"tipo": "saida", "dados": dados}))
            codigo = processo.exitstatus
            await ws.send_text(json.dumps({"tipo": "saiu", "codigo": codigo}))

        envio = asyncio.create_task(enviar_saida())
        try:
            while True:
                pedido = json.loads(await ws.receive_text())
                if pedido.get("tipo") == "entrada" and isinstance(pedido.get("dados"), str):
                    processo.write(pedido["dados"])
                elif pedido.get("tipo") == "tamanho":
                    processo.setwinsize(int(pedido.get("rows", 24)), int(pedido.get("cols", 100)))
        except (WebSocketDisconnect, ValueError, RuntimeError):
            pass
        finally:
            envio.cancel()
            if processo.isalive():
                processo.terminate(force=True)


def projeto_do_workspace(ws: Workspace) -> Projeto:
    return Projeto(ws.nome, ws.raiz)
