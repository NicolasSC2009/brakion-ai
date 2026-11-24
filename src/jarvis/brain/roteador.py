"""Escolhe quais ferramentas mandar ao LLM em cada pedido.

Por quê: o plano gratuito do Groq permite 8.000 tokens por minuto. Com as
27 ferramentas, cada chamada ia com ~4–5 mil tokens; uma pergunta com
ferramenta (duas chamadas) já estourava o limite. Mandando só as categorias
relevantes, a chamada cai para ~1–1,5 mil tokens.

Como: cada skill pertence a uma categoria (o nome do módulo onde está). As
palavras do pedido apontam as categorias; as do pedido anterior continuam
valendo uma vez ("e amanhã?" depois de "como está o tempo?"). Sem nenhuma
pista, vão as categorias mais genéricas. Errar para mais é barato; errar
para menos faria o LLM dizer que não sabe fazer algo que sabe.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from jarvis.skills.base import Skill
from jarvis.skills.web import normalizar_nome

# Radicais (sem acento), casados no começo de palavra.
_PALAVRAS: dict[str, tuple[str, ...]] = {
    "apps": ("abr", "fech", "programa", "aplicativo", "app", "inicia", "execut"),
    "web": (
        "site",
        "pesquis",
        "procur",
        "busc",
        "google",
        "youtube",
        "wikipedia",
        "abr",
        "navegador",
        "pagina",
        "noticia",
        "link",
    ),
    "media": (
        "volume",
        "som",
        "musica",
        "mudo",
        "mut",
        "paus",
        "play",
        "toc",
        "proxima",
        "anterior",
        "faixa",
        "spotify",
        "playlist",
    ),
    "clima": (
        "tempo",
        "clima",
        "chuv",
        "chov",
        "temperatura",
        "graus",
        "previsao",
        "frio",
        "calor",
        "nublado",
        "vento",
        "sol",
    ),
    "lembretes": (
        "lembr",
        "timer",
        "cronometro",
        "alarme",
        "despert",
        "minuto",
        "segundo",
        "agenda",
        "avis",
        "cancel",
    ),
    "memoria": (
        "lembr",
        "esquec",
        "memoria",
        "favorit",
        "anot",
        "guard",
        "sabe sobre",
        "meu ",
        "minha ",
    ),
    "ditado": ("digit", "ditado", "escrev", "dita"),
    "tela": ("tela", "print", "captur", "screenshot", "monitor"),
    "sistema": (
        "deslig",
        "reinici",
        "bloque",
        "suspend",
        "hibern",
        "computador",
        "pc ",
        "cancel",
    ),
    "info": ("hora", "data", "dia ", "semana"),
    "noticias": (
        "notic",
        "manchete",
        "aconte",
        "novidade",
        "placar",
        "resultado",
        "time",
        "campeonato",
        "partida",
        "ganhou",
        "perdeu",
        "eleic",
        "mundo",
        "hoje",
    ),
    "agente_jogos": ("sozinho", "dino", "dinossauro", "pra mim", "para mim", "joga", "jogar"),
    "jogos": (
        "jog",
        "brinc",
        "forca",
        "velha",
        "quiz",
        "adivinh",
        "pedra",
        "papel",
        "tesoura",
        "partida",
        "jokenpo",
    ),
    "programacao": (
        "projeto",
        "codigo",
        "program",
        "git",
        "commit",
        "comit",
        "pull",
        "branch",
        "ramo",
        "repositorio",
        "teste",
        "build",
        "compil",
        "script",
        "servidor",
        "vscode",
        "vs code",
        "visual studio",
        "editor",
        "funcao",
        "classe",
        "arquivo",
        "erro",
        "bug",
        "depur",
        "lint",
        "npm",
        "rascunho",
        "revis",
        "corrig",
        "consert",
        "refator",
        "otimiz",
        "copiei",
        "copiado",
        "area de transferencia",
        "terminal",
        "tarefa",
        "mudanc",
        "alterac",
        "python",
        "javascript",
        "typescript",
        "react",
        "html",
        "css",
        "api",
        "endpoint",
        "dev",
    ),
    "janelas": (
        "janela",
        "minimiz",
        "maximiz",
        "restaur",
        "encaix",
        "lado a lado",
        "metade",
        "alterna",
        "muda pr",
        "muda para",
        "troca pr",
        "troca para",
        "volta pr",
        "frente",
        "area de trabalho",
        "esquerda",
        "direita",
        "fech",
    ),
    "arquivos": (
        "arquivo",
        "pasta",
        "download",
        "baixad",
        "document",
        "imagens",
        "fotos",
        "videos",
        "musicas",
        "area de trabalho",
        "organiz",
        "arrum",
        "apag",
        "exclu",
        "lixeira",
        "delet",
        "procur",
        "ach",
        "espaco",
        "maior",
        "primeiro",
        "segundo",
        "terceiro",
        "desfaz",
        "pdf",
        "planilha",
    ),
    "computador": (
        "computador",
        "pc ",
        "lento",
        "travand",
        "pesad",
        "memoria",
        "ram",
        "processador",
        "cpu",
        "disco",
        "espaco",
        "bateria",
        "configurac",
        "ajuste",
        "bluetooth",
        "wifi",
        "wi fi",
        "rede",
        "impressora",
        "notificac",
        "atualizac",
        "windows update",
        "papel de parede",
        "tema",
        "copi",
        "cola",
        "traduz",
        "tradu",
        "corrig",
        "resum",
        "texto",
    ),
    "utilitarias": ("perturb", "sabe fazer", "consegue fazer", "comando", "habilidade", "ajuda"),
}
PADRAO = frozenset({"apps", "web", "utilitarias"})
_REGRAS = {
    categoria: re.compile(r"\b(?:" + "|".join(re.escape(p) for p in palavras) + ")")
    for categoria, palavras in _PALAVRAS.items()
}


def categoria(skill: Skill) -> str:
    return skill.func.__module__.rsplit(".", 1)[-1]


def categorias_do_texto(texto: str) -> set[str]:
    alvo = normalizar_nome(texto) + " "
    return {nome for nome, regra in _REGRAS.items() if regra.search(alvo)}


def selecionar(
    texto: str, skills: Iterable[Skill], anteriores: Iterable[str] = ()
) -> tuple[list[Skill], set[str]]:
    """Devolve as skills a oferecer e as categorias detectadas NESTE texto."""
    detectadas = categorias_do_texto(texto)
    escolhidas = detectadas | set(anteriores)
    if not escolhidas:
        escolhidas = set(PADRAO)
    return [s for s in skills if categoria(s) in escolhidas], detectadas
