"""Servidor local do Brakion.AI (FastAPI): `python -m jarvis --servidor`.

Segurança (ver docs/SEGURANCA.md):
- escuta só em 127.0.0.1, numa porta livre escolhida na hora;
- token aleatório por execução, exigido no HTTP (cabeçalho Authorization) e no
  WebSocket (primeira mensagem); sem ele, 401 / conexão fechada;
- confere o cabeçalho Host (impede que um site, via DNS rebinding, fale com o cérebro);
- a interface é servida pelo próprio servidor (mesma origem: sem CORS aberto).
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import secrets
import socket
import sys
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from jarvis.api.ajustes import criar_rotas_ajustes
from jarvis.api.armazem import TITULO_PADRAO, Armazem, titulo_da_mensagem
from jarvis.api.chat import Confirmacoes, SessaoChat
from jarvis.api.code import (
    MODOS,
    AssistenteCode,
    ContextoCode,
    Workspaces,
    criar_rotas,
    criar_terminal,
    projeto_do_workspace,
    registro_code,
)
from jarvis.api.projetos import contexto_do_projeto, criar_rotas_projetos
from jarvis.api.voz import ControleVoz, criar_rotas_voz
from jarvis.config import RAIZ_PROJETO, Config

log = logging.getLogger(__name__)

VERSAO = "0.1.0"
PASTA_INTERFACE = RAIZ_PROJETO / "desktop" / "dist"
MAX_SESSOES = 12  # conversas com o Assistente em memória ao mesmo tempo


class Estado:
    """Tudo que as rotas compartilham (injetado em `criar_app`, falso nos testes)."""

    def __init__(
        self,
        cfg: Config,
        token: str,
        armazem: Armazem,
        criar_assistente: Callable[..., Any],
        registro: Any,
        llm: Any,
        banco: Any = None,
        dev: Any = None,
        lixeira: Callable[[str], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.dev = dev  # ServicoDev compartilhado: projetos e "projeto atual" das skills
        self.workspaces = Workspaces(lixeira)
        self.voz = ControleVoz(cfg)
        # Nos testes: config, preferências, autostart e "abrir pasta" falsos.
        self.opcoes_ajustes: dict[str, Any] = {}
        self.token = token
        self.armazem = armazem
        self.criar_assistente = criar_assistente
        self.registro = registro
        self.llm = llm
        self.banco = banco
        self.sessoes: OrderedDict[int, SessaoChat] = OrderedDict()
        self.hosts_permitidos: set[str] = {"127.0.0.1", "localhost", "testserver"}

    def sessao(
        self, conversa_id: int, canal: str = "chat", projeto_id: int | None = None
    ) -> SessaoChat:
        sessao = self.sessoes.get(conversa_id)
        if sessao is None:
            if canal == "chat" and projeto_id is not None:
                # Conversa de um projeto: o contexto dele (relido a cada pergunta, as
                # notas podem mudar) vai junto no prompt.
                sessao = SessaoChat(
                    conversa_id,
                    self.armazem,
                    self.criar_assistente,
                    self.registro,
                    self.cfg.memoria.max_trocas,
                    contexto_extra=lambda: contexto_do_projeto(
                        self.armazem.obter_projeto(projeto_id)
                    ),
                )
            elif canal == "code":
                guarda: dict[str, SessaoChat] = {}
                sessao = SessaoChat(
                    conversa_id,
                    self.armazem,
                    self.criar_assistente,
                    registro_code(),
                    self.cfg.memoria.max_trocas,
                    canal="code",
                )
                guarda["sessao"] = sessao
            else:
                sessao = SessaoChat(
                    conversa_id,
                    self.armazem,
                    self.criar_assistente,
                    self.registro,
                    self.cfg.memoria.max_trocas,
                )
            self.sessoes[conversa_id] = sessao
            while len(self.sessoes) > MAX_SESSOES:
                self.sessoes.popitem(last=False)
        self.sessoes.move_to_end(conversa_id)
        return sessao


# ---------------------------------------------------------------- contratos


class NovaConversa(BaseModel):
    titulo: str = Field(default=TITULO_PADRAO, max_length=120)


class MudancaConversa(BaseModel):
    titulo: str | None = Field(default=None, max_length=120)
    fixada: bool | None = None
    arquivada: bool | None = None
    projeto_id: int | None = None  # só vale se vier no corpo (null = tira do projeto)


class NovoFato(BaseModel):
    texto: str = Field(min_length=1, max_length=500)


def _token_ok(estado: Estado, recebido: str | None) -> bool:
    return recebido is not None and hmac.compare_digest(recebido, estado.token)


def criar_app(estado: Estado, pasta_interface: Path | None = PASTA_INTERFACE) -> FastAPI:
    app = FastAPI(title="Brakion.AI", version=VERSAO, docs_url=None, redoc_url=None)
    app.state.spike = estado

    @app.middleware("http")
    async def conferir_host(request: Request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in estado.hosts_permitidos:
            return JSONResponse({"detail": "host não permitido"}, status_code=403)
        return await call_next(request)

    def exigir_token(request: Request) -> None:
        cabecalho = request.headers.get("authorization", "")
        recebido = cabecalho[7:] if cabecalho.lower().startswith("bearer ") else None
        if not _token_ok(estado, recebido):
            raise HTTPException(401, "token inválido")

    protegido = [Depends(exigir_token)]

    # ------------------------------------------------------------ estado

    @app.get("/api/saude", dependencies=protegido)
    def saude() -> dict:
        descansando = set(estado.llm.descansando()) if hasattr(estado.llm, "descansando") else set()
        provedores = [
            {"nome": p.nome, "disponivel": p.disponivel(), "descansando": p.nome in descansando}
            for p in getattr(estado.llm, "provedores", [])
        ]
        fatos = len(estado.banco.listar_fatos(limite=10_000)) if estado.banco else None
        return {
            "versao": VERSAO,
            "assistente": estado.cfg.assistente.nome,
            "tratamento": estado.cfg.assistente.tratamento,
            "cerebro": {
                "pronto": any(p["disponivel"] for p in provedores),
                "provedores": provedores,
                "ultimo": getattr(estado.llm, "ultimo_provedor", None),
            },
            "ferramentas": len(estado.registro.listar()),
            "memoria": {"disponivel": estado.banco is not None, "fatos": fatos},
            "voz": estado.voz.para_json(),
        }

    # ------------------------------------------------------------ conversas

    @app.get("/api/conversas", dependencies=protegido)
    def listar(arquivadas: bool = False) -> list[dict]:
        return [c.para_json() for c in estado.armazem.listar_conversas(arquivadas)]

    @app.post("/api/conversas", dependencies=protegido, status_code=201)
    def criar(corpo: NovaConversa) -> dict:
        return estado.armazem.criar_conversa(corpo.titulo).para_json()

    @app.patch("/api/conversas/{conversa_id}", dependencies=protegido)
    def mudar(conversa_id: int, corpo: MudancaConversa) -> dict:
        extra = {}
        if "projeto_id" in corpo.model_fields_set:
            if corpo.projeto_id is not None and not estado.armazem.obter_projeto(corpo.projeto_id):
                raise HTTPException(404, "projeto não encontrado")
            extra["projeto_id"] = corpo.projeto_id
            estado.sessoes.pop(conversa_id, None)  # o contexto da conversa mudou
        conversa = estado.armazem.atualizar_conversa(
            conversa_id, corpo.titulo, corpo.fixada, corpo.arquivada, **extra
        )
        if conversa is None:
            raise HTTPException(404, "conversa não encontrada")
        return conversa.para_json()

    @app.delete("/api/conversas/{conversa_id}", dependencies=protegido, status_code=204)
    def excluir(conversa_id: int) -> None:
        if not estado.armazem.excluir_conversa(conversa_id):
            raise HTTPException(404, "conversa não encontrada")
        estado.sessoes.pop(conversa_id, None)

    @app.get("/api/conversas/{conversa_id}/mensagens", dependencies=protegido)
    def mensagens(conversa_id: int) -> list[dict]:
        if estado.armazem.obter_conversa(conversa_id) is None:
            raise HTTPException(404, "conversa não encontrada")
        return [m.para_json() for m in estado.armazem.listar_mensagens(conversa_id)]

    @app.get("/api/busca", dependencies=protegido)
    def busca(q: str) -> dict:
        termo = q.strip()
        if len(termo) < 2:
            return {"conversas": [], "memoria": []}
        fatos = estado.banco.buscar_fatos(termo) if estado.banco else []
        return {
            "conversas": [c.para_json() for c in estado.armazem.buscar(termo)],
            "memoria": [{"id": f.id, "texto": f.texto} for f in fatos],
        }

    # ------------------------------------------------------------ memória (jarvis.db)

    @app.get("/api/memoria", dependencies=protegido)
    def memoria() -> list[dict]:
        if estado.banco is None:
            raise HTTPException(503, "memória indisponível")
        return [{"id": f.id, "texto": f.texto} for f in estado.banco.listar_fatos(limite=10_000)]

    @app.post("/api/memoria", dependencies=protegido, status_code=201)
    def lembrar(corpo: NovoFato) -> dict:
        if estado.banco is None:
            raise HTTPException(503, "memória indisponível")
        id_ = estado.banco.adicionar_fato(corpo.texto.strip())
        return {"id": id_, "texto": corpo.texto.strip()}

    @app.delete("/api/memoria/{fato_id}", dependencies=protegido, status_code=204)
    def esquecer(fato_id: int) -> None:
        if estado.banco is None:
            raise HTTPException(503, "memória indisponível")
        if not estado.banco.remover_fatos([fato_id]):
            raise HTTPException(404, "fato não encontrado")

    # ------------------------------------------------------------ chat

    @app.websocket("/ws/chat")
    async def chat(ws: WebSocket) -> None:
        host = (ws.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in estado.hosts_permitidos:
            await ws.close(code=4403)
            return
        await ws.accept()
        # Navegadores não mandam cabeçalho no WebSocket: o token vem na 1ª mensagem.
        try:
            primeira = json.loads(await asyncio.wait_for(ws.receive_text(), 5))
        except (TimeoutError, ValueError, WebSocketDisconnect):
            await ws.close(code=4401)
            return
        if primeira.get("tipo") != "autenticar" or not _token_ok(estado, primeira.get("token")):
            await ws.close(code=4401)
            return

        trava_envio = asyncio.Lock()

        async def emitir(evento: dict[str, Any]) -> None:
            async with trava_envio:
                await ws.send_text(json.dumps(evento, ensure_ascii=False))

        confirmacoes = Confirmacoes(emitir)
        geracao: asyncio.Task | None = None
        await emitir({"tipo": "pronto"})

        async def gerar(conversa_id: int | None, texto: str, pedido: dict) -> None:
            conversa = estado.armazem.obter_conversa(conversa_id) if conversa_id else None
            canal = conversa.tipo if conversa else str(pedido.get("canal", "chat"))
            area = None
            if canal == "code":
                try:
                    area = estado.workspaces.obter(str(pedido.get("workspace", "")))
                except HTTPException:
                    await emitir(
                        {"tipo": "erro", "detalhe": "Abra um projeto no Brakion CODE antes."}
                    )
                    return
            if conversa is None:
                projeto_id = pedido.get("projeto_id") if canal == "chat" else None
                if projeto_id is not None and not estado.armazem.obter_projeto(int(projeto_id)):
                    projeto_id = None
                conversa = estado.armazem.criar_conversa(
                    titulo_da_mensagem(texto),
                    canal,
                    str(area.raiz) if area else None,
                    int(projeto_id) if projeto_id is not None else None,
                )
                await emitir({"tipo": "conversa", "conversa": conversa.para_json()})
            elif conversa.titulo == TITULO_PADRAO:
                conversa = estado.armazem.atualizar_conversa(conversa.id, titulo_da_mensagem(texto))
                await emitir({"tipo": "conversa", "conversa": conversa.para_json()})
            pergunta = estado.armazem.adicionar_mensagem(conversa.id, "usuario", texto)
            await emitir({"tipo": "usuario", "mensagem": pergunta.para_json()})
            await emitir({"tipo": "pensando", "conversa_id": conversa.id})
            sessao = estado.sessao(conversa.id, canal, conversa.projeto_id)
            if conversa.projeto_id is not None:
                projeto = estado.armazem.obter_projeto(conversa.projeto_id)
                estado.armazem.tocar_projeto(conversa.projeto_id)
                if projeto and projeto.caminho and sessao.assistente.ctx.dev is not None:
                    # git e tarefas das skills agem na pasta do projeto
                    from pathlib import Path

                    from jarvis.dev.projetos import Projeto as ProjetoDev

                    sessao.assistente.ctx.dev.atual = ProjetoDev(
                        projeto.nome, Path(projeto.caminho)
                    )
            if area is not None:
                modo = pedido.get("modo") if pedido.get("modo") in MODOS else "assistido"
                anexos = [str(c) for c in pedido.get("contexto") or []][:10]
                aberto = pedido.get("arquivo_aberto")
                sessao.code = ContextoCode(area, modo, anexos, str(aberto) if aberto else None)
                sessao.assistente.ctx.code = sessao.code
                if sessao.assistente.ctx.dev is not None:
                    sessao.assistente.ctx.dev.atual = projeto_do_workspace(area)
            try:
                resposta = await sessao.responder(texto, emitir, confirmacoes.perguntar)
            except asyncio.CancelledError:
                confirmacoes.cancelar_todas()
                await emitir({"tipo": "cancelado", "conversa_id": conversa.id})
                raise
            except Exception as erro:
                log.exception("Falha ao responder no chat")
                salva = estado.armazem.adicionar_mensagem(
                    conversa.id, "assistente", f"Erro: {type(erro).__name__}", "erro"
                )
                await emitir(
                    {
                        "tipo": "erro",
                        "conversa_id": conversa.id,
                        "detalhe": f"{type(erro).__name__}: {erro}"[:300],
                        "mensagem": salva.para_json(),
                    }
                )
                return
            salva = estado.armazem.adicionar_mensagem(
                conversa.id,
                "assistente",
                resposta or "(sem resposta)",
                ferramentas=sessao.registro.atividade,
            )
            await emitir({"tipo": "fim", "mensagem": salva.para_json()})

        try:
            while True:
                try:
                    pedido = json.loads(await ws.receive_text())
                except ValueError:
                    await emitir({"tipo": "erro", "detalhe": "mensagem inválida"})
                    continue
                tipo = pedido.get("tipo")
                if tipo == "enviar":
                    texto = str(pedido.get("texto", "")).strip()
                    if not texto or len(texto) > 20_000:
                        await emitir({"tipo": "erro", "detalhe": "texto vazio ou grande demais"})
                    elif geracao is not None and not geracao.done():
                        await emitir({"tipo": "erro", "detalhe": "espere a resposta atual"})
                    else:
                        geracao = asyncio.create_task(
                            gerar(pedido.get("conversa_id"), texto, pedido)
                        )
                elif tipo == "cancelar":
                    if geracao is not None and not geracao.done():
                        geracao.cancel()
                elif tipo == "confirmacao":
                    confirmacoes.responder(int(pedido.get("id", 0)), pedido.get("resposta") is True)
                elif tipo == "ping":
                    await emitir({"tipo": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            confirmacoes.cancelar_todas()
            if geracao is not None and not geracao.done():
                geracao.cancel()

    # ------------------------------------------------------------ Brakion CODE

    app.include_router(criar_rotas(estado, protegido))
    app.include_router(criar_rotas_projetos(estado, protegido))
    app.include_router(criar_rotas_voz(estado, protegido))
    app.include_router(criar_rotas_ajustes(estado, protegido, **estado.opcoes_ajustes))
    criar_terminal(estado, app, lambda recebido: _token_ok(estado, recebido))

    # ------------------------------------------------------------ interface

    if pasta_interface is not None and (pasta_interface / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=pasta_interface / "assets"), name="assets")

        @app.get("/{caminho:path}", include_in_schema=False)
        def interface(caminho: str) -> FileResponse:
            arquivo = (pasta_interface / caminho).resolve()
            if caminho and arquivo.is_file() and arquivo.is_relative_to(pasta_interface.resolve()):
                return FileResponse(arquivo)
            return FileResponse(pasta_interface / "index.html")

    return app


# ---------------------------------------------------------------- execução


def montar_estado(cfg: Config, token: str) -> tuple[Estado, Any]:
    """Liga o cérebro de verdade: LLM, banco de fatos, serviços e registro de skills."""
    from jarvis.brain.fabrica import criar_llm
    from jarvis.core.assistant import Assistente
    from jarvis.core.servicos import criar_servicos
    from jarvis.skills.registry import REGISTRO, descobrir_skills

    descobrir_skills()
    servicos = criar_servicos(cfg)
    llm = criar_llm(cfg)

    from jarvis import winapi
    from jarvis.dev.programador import criar_llm_de_codigo
    from jarvis.dev.servico import ServicoDev

    dev = ServicoDev(cfg.programacao)
    # Uma tentativa por modelo: no limite, passa logo para o próximo.
    llm_code = criar_llm_de_codigo(cfg, cfg.programacao.agente, max_tentativas=1)

    def criar_assistente(registro, confirmar, canal="chat", contexto_extra=None) -> Assistente:
        classe, modelo = (AssistenteCode, llm_code) if canal == "code" else (Assistente, llm)
        return classe(
            cfg,
            modelo,
            registro=registro,
            confirmar=confirmar,
            servicos={**servicos.para_skills(), "dev": dev},
            canal=canal,
            contexto_extra=contexto_extra,
        )

    armazem = Armazem(RAIZ_PROJETO / "data" / "spike.db")
    estado = Estado(
        cfg,
        token,
        armazem,
        criar_assistente,
        REGISTRO,
        llm,
        servicos.banco,
        dev=dev,
        lixeira=winapi.mandar_para_lixeira,
    )
    return estado, servicos


def executar_servidor(cfg: Config, porta: int = 0) -> int:
    import uvicorn

    from jarvis import winapi
    from jarvis.core.servicos import frase_do_lembrete

    # O Electron manda o token (assim ele religa o cérebro sem recarregar a tela). Sai do
    # ambiente já: o terminal do CODE e os programas abertos não podem herdar.
    token = os.environ.pop("SPIKE_TOKEN_SERVIDOR", "")
    if len(token) < 32:
        token = secrets.token_urlsafe(32)
    estado, servicos = montar_estado(cfg, token)

    async def avisar_lembrete(lembrete, atrasado: bool) -> None:
        frase = frase_do_lembrete(lembrete, atrasado, cfg.assistente.tratamento)
        await asyncio.to_thread(winapi.notificar, "Brakion.AI", frase)

    servicos.agendador.ao_disparar = avisar_lembrete
    app = criar_app(estado)

    soquete = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        soquete.bind(("127.0.0.1", porta))
    except OSError:
        # Porta preferida ocupada (ex.: outro servidor aberto): usa uma livre.
        soquete.bind(("127.0.0.1", 0))
    porta_real = soquete.getsockname()[1]

    config = uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off")
    servidor = uvicorn.Server(config)

    async def principal() -> None:
        agendador = asyncio.create_task(servicos.agendador.executar())
        servir = asyncio.create_task(servidor.serve(sockets=[soquete]))
        while not servidor.started and not servir.done():
            await asyncio.sleep(0.05)
        if servidor.started:
            # Uma linha JSON na saída: é assim que o app desktop descobre porta e token.
            print(json.dumps({"spike": "pronto", "porta": porta_real, "token": token}), flush=True)
            log.info("Servidor do Brakion.AI em 127.0.0.1:%d", porta_real)
        try:
            await servir
        finally:
            agendador.cancel()
            await asyncio.to_thread(estado.voz.desligar, 5)

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(principal())
    estado.armazem.fechar()
    servicos.banco.fechar()
    print(json.dumps({"spike": "encerrado"}), file=sys.stderr, flush=True)
    return 0
