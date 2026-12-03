"""Brakion CODE no servidor: workspaces, arquivos, propostas, git e terminal.

O agente (ferramentas, instruções e laço) está em `agente.py`.

O terminal é seu: o que você digita vai para um PowerShell/CMD de verdade, na pasta do
projeto. O agente NÃO digita no terminal.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from jarvis.api.agente import (
    MODOS,
    AssistenteCode,
    ContextoCode,
    registro_code,
)
from jarvis.api.workspace import CaminhoInvalido, Conflito, Workspace, validar_raiz
from jarvis.config import RAIZ_PROJETO
from jarvis.dev import git
from jarvis.dev.projetos import Projeto

__all__ = ["MODOS", "AssistenteCode", "ContextoCode", "registro_code"]

log = logging.getLogger(__name__)

PASTA_BACKUPS = RAIZ_PROJETO / "data" / "backups"
PASTA_RASCUNHOS = RAIZ_PROJETO / "data" / "code"
_NOME_PROJETO = re.compile(r"^[\w][\w .-]{0,60}$")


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


class NovoProjeto(BaseModel):
    pasta: str = Field(min_length=3, max_length=400)
    nome: str = Field(min_length=1, max_length=61)


class MensagemCommit(BaseModel):
    mensagem: str = Field(min_length=3, max_length=200)


class Renomear(BaseModel):
    de: str = Field(min_length=1, max_length=500)
    para: str = Field(min_length=1, max_length=500)


class Workspaces:
    """Projetos abertos nesta execução do servidor (por id curto)."""

    def __init__(self, lixeira=None) -> None:
        self._por_id: dict[str, Workspace] = {}
        self._lixeira = lixeira

    def abrir(self, caminho: str) -> tuple[str, Workspace]:
        raiz = validar_raiz(caminho)
        id_ = hashlib.sha256(str(raiz).lower().encode()).hexdigest()[:12]
        if id_ not in self._por_id:
            self._por_id[id_] = Workspace(
                raiz, PASTA_BACKUPS, self._lixeira, PASTA_RASCUNHOS / f"{id_}.json"
            )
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

    @rotas.post("/novo", status_code=201)
    def novo_projeto(corpo: NovoProjeto) -> dict:
        """Cria uma pasta VAZIA para um projeto novo, onde você escolheu, e abre."""
        nome = corpo.nome.strip()
        if not _NOME_PROJETO.match(nome) or nome.endswith("."):
            raise HTTPException(400, "use letras, números, espaço, ponto, hífen ou _ no nome")
        pai = Path(corpo.pasta).expanduser()
        if not pai.is_absolute() or not pai.is_dir():
            raise HTTPException(400, "escolha uma pasta que existe")
        alvo = pai / nome
        if alvo.exists():
            raise HTTPException(409, "já existe uma pasta com esse nome aí")
        alvo.mkdir()
        try:
            id_, ws = workspaces.abrir(str(alvo))
        except CaminhoInvalido as erro:
            alvo.rmdir()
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

    @rotas.get("/{ws_id}/rascunho")
    def rascunho(ws_id: str) -> dict:
        ws = workspaces.obter(ws_id)
        return {
            "plano": ws.plano,
            "comandos": ws.comandos,
            "pode_desfazer": ws.pode_desfazer(),
        }

    @rotas.delete("/{ws_id}/plano", status_code=204)
    def limpar_plano(ws_id: str) -> None:
        ws = workspaces.obter(ws_id)
        ws.definir_plano([])
        ws.sugerir_comandos([])

    @rotas.post("/{ws_id}/propostas/aceitar-todas")
    def aceitar_todas(ws_id: str) -> list[dict]:
        return [p.para_json() for p in workspaces.obter(ws_id).aceitar_todas()]

    @rotas.post("/{ws_id}/propostas/rejeitar-todas")
    def rejeitar_todas(ws_id: str) -> list[dict]:
        return [p.para_json() for p in workspaces.obter(ws_id).rejeitar_todas()]

    @rotas.post("/{ws_id}/desfazer")
    def desfazer(ws_id: str) -> dict:
        try:
            return workspaces.obter(ws_id).desfazer_lote()
        except KeyError as erro:
            raise HTTPException(409, "nada a desfazer") from erro
        except (OSError, RuntimeError, CaminhoInvalido, Conflito) as erro:
            raise _erro_arquivo(erro) from erro

    # ------------------------------------------------------------ git (só leitura e commit)

    def _permitidos() -> list[str]:
        return estado.cfg.programacao.programas_permitidos

    @rotas.get("/{ws_id}/git")
    def git_status(ws_id: str) -> dict:
        ws = workspaces.obter(ws_id)
        try:
            # Só a raiz do próprio projeto: pasta dentro de outro repositório não conta.
            if not (ws.raiz / ".git").exists():
                return {"git": False}
            st = git.status(ws.raiz, _permitidos())
        except Exception as erro:
            log.info("git status: %s", erro)
            return {"git": False}
        arquivos = [
            *({"caminho": c, "tipo": "modificado"} for c in st.modificados),
            *({"caminho": c, "tipo": "novo"} for c in st.novos_adicionados),
            *({"caminho": c, "tipo": "novo"} for c in st.nao_rastreados),
            *({"caminho": c, "tipo": "apagado"} for c in st.apagados),
            *({"caminho": c, "tipo": "conflito"} for c in st.conflitos),
        ]
        return {"git": True, "ramo": st.ramo, "a_frente": st.a_frente, "arquivos": arquivos}

    @rotas.get("/{ws_id}/git/original")
    def git_original(ws_id: str, caminho: str) -> dict:
        """O arquivo como está no último commit (para comparar no diff)."""
        ws = workspaces.obter(ws_id)
        try:
            relativo = ws.relativo(ws.resolver(caminho, deve_existir=False))
        except CaminhoInvalido as erro:
            raise _erro_arquivo(erro) from erro
        execucao = git.rodar(
            ["git", "show"], ws.raiz, _permitidos(), git.TIMEOUT_LEITURA_S, [f"HEAD:{relativo}"]
        )
        return {"conteudo": execucao.saida if execucao.ok else ""}

    @rotas.post("/{ws_id}/git/commit")
    def git_commit(ws_id: str, corpo: MensagemCommit) -> dict:
        ws = workspaces.obter(ws_id)
        if not (ws.raiz / ".git").exists():
            raise HTTPException(400, "este projeto não usa git")
        try:
            st = git.status(ws.raiz, _permitidos())
            if st.conflitos:
                raise HTTPException(409, "há conflitos para resolver antes do commit")
            seguros, barrados = git.arquivos_novos_seguros(st)
            execucao = git.commit(ws.raiz, _permitidos(), corpo.mensagem, seguros)
        except (ValueError, git.ErroGit) as erro:
            raise HTTPException(400, str(erro)) from erro
        if not execucao.ok:
            raise HTTPException(400, execucao.saida.strip()[-300:] or "o commit falhou")
        return {"fora": barrados}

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
