"""Projetos do Brakion.AI: organizam conversas e dão contexto a elas.

Um projeto tem nome, descrição, ícone, cor, uma pasta opcional e NOTAS (decisões,
combinados, o que o Brakion deve saber). Toda conversa ligada ao projeto recebe esse
contexto no prompt. Isso é separado da memória de longo prazo (o que o Brakion sabe de
você): o contexto de um projeto só vale nas conversas dele.
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from jarvis.api.armazem import Projeto
from jarvis.api.workspace import CaminhoInvalido, validar_raiz
from jarvis.dev.contexto import arvore

ICONES = (
    "folder", "code", "rocket", "book", "briefcase", "gamepad", "graduation-cap",
    "heart", "map", "music", "palette", "shield", "sparkles", "terminal", "globe", "database",
)  # fmt: skip
CORES = ("indigo", "ciano", "verde", "ambar", "coral", "rosa", "violeta", "cinza")
MAX_NOTAS = 8000


class NovoProjeto(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    descricao: str = Field(default="", max_length=500)
    icone: str = "folder"
    cor: str = "indigo"
    caminho: str | None = Field(default=None, max_length=500)


class MudancaProjeto(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=80)
    descricao: str | None = Field(default=None, max_length=500)
    icone: str | None = None
    cor: str | None = None
    caminho: str | None = Field(default=None, max_length=500)
    notas: str | None = Field(default=None, max_length=MAX_NOTAS)
    arquivado: bool | None = None


def _validar(dados: dict[str, Any]) -> dict[str, Any]:
    if dados.get("icone") is not None and dados["icone"] not in ICONES:
        raise HTTPException(400, "ícone inválido")
    if dados.get("cor") is not None and dados["cor"] not in CORES:
        raise HTTPException(400, "cor inválida")
    if dados.get("caminho"):
        try:
            dados["caminho"] = str(validar_raiz(dados["caminho"]))
        except CaminhoInvalido as erro:
            raise HTTPException(400, f"pasta inválida: {erro}") from erro
    return dados


def contexto_do_projeto(projeto: Projeto | None) -> str:
    """Texto acrescentado ao prompt nas conversas do projeto."""
    if projeto is None:
        return ""
    partes = [f'Esta conversa faz parte do projeto "{projeto.nome}" do usuário.']
    if projeto.descricao:
        partes.append(f"Sobre o projeto: {projeto.descricao}")
    if projeto.notas.strip():
        partes.append(
            "Notas e decisões do projeto (escritas pelo usuário; considere nas respostas):\n"
            + projeto.notas.strip()[:MAX_NOTAS]
        )
    if projeto.caminho and os.path.isdir(projeto.caminho):
        from pathlib import Path

        arquivos = arvore(Path(projeto.caminho))[:60]
        partes.append(
            f"Pasta do projeto: {projeto.caminho}. As ferramentas de git e de tarefas agem nela."
            + ("\nArquivos (parcial):\n" + "\n".join(arquivos) if arquivos else "")
        )
    return "\n\n".join(partes)


def criar_rotas_projetos(estado: Any, dependencias: list) -> APIRouter:
    rotas = APIRouter(prefix="/api/projetos", dependencies=dependencias)
    armazem = estado.armazem

    def _obter(id_: int) -> Projeto:
        projeto = armazem.obter_projeto(id_)
        if projeto is None:
            raise HTTPException(404, "projeto não encontrado")
        return projeto

    @rotas.get("")
    def listar(arquivados: bool = False) -> dict:
        return {
            "projetos": [p.para_json() for p in armazem.listar_projetos(arquivados)],
            "icones": list(ICONES),
            "cores": list(CORES),
        }

    @rotas.post("", status_code=201)
    def criar(corpo: NovoProjeto) -> dict:
        dados = _validar(corpo.model_dump())
        return armazem.criar_projeto(**dados).para_json()

    @rotas.get("/{id_}")
    def obter(id_: int) -> dict:
        projeto = _obter(id_)
        armazem.tocar_projeto(id_)
        conversas = armazem.listar_conversas(projeto_id=id_)
        return {**projeto.para_json(), "lista_conversas": [c.para_json() for c in conversas]}

    @rotas.patch("/{id_}")
    def mudar(id_: int, corpo: MudancaProjeto) -> dict:
        _obter(id_)
        dados = _validar(
            {k: v for k, v in corpo.model_dump().items() if k in corpo.model_fields_set}
        )
        if "caminho" in dados and not dados["caminho"]:
            dados["caminho"] = None
        return armazem.atualizar_projeto(id_, **dados).para_json()

    @rotas.delete("/{id_}", status_code=204)
    def excluir(id_: int) -> None:
        if not armazem.excluir_projeto(id_):
            raise HTTPException(404, "projeto não encontrado")

    @rotas.post("/{id_}/abrir-pasta", status_code=204)
    def abrir_pasta(id_: int) -> None:
        projeto = _obter(id_)
        if not projeto.caminho or not os.path.isdir(projeto.caminho):
            raise HTTPException(400, "o projeto não tem uma pasta (ou ela não existe mais)")
        from pathlib import Path

        from jarvis.dev.servico import abrir_no_explorer

        abrir_no_explorer(Path(projeto.caminho))

    return rotas
