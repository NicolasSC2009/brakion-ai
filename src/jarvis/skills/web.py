"""Skills de web: abrir site e pesquisar no navegador padrão.

Por segurança, só abrimos URLs http/https com um nome de domínio válido.
Isso impede o LLM de abrir `file://`, `javascript:`, caminhos locais ou
programas disfarçados de "site".
"""

from __future__ import annotations

import re
import unicodedata
import webbrowser
from typing import Annotated, Literal
from urllib.parse import quote_plus, urlsplit

from pydantic import Field

from jarvis.skills.base import SkillContext, SkillResult, skill

_ESQUEMAS_PERMITIDOS = {"http", "https"}
_ROTULO = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_DOMINIO = re.compile(rf"^{_ROTULO}(\.{_ROTULO})*\.[a-z]{{2,63}}$", re.IGNORECASE)


def normalizar_nome(texto: str) -> str:
    """Minúsculas, sem acentos e sem espaços nas pontas (para comparar nomes)."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def validar_url(url: str) -> str | None:
    """Devolve a URL se for segura para abrir; senão, None."""
    if any(c.isspace() for c in url):
        return None
    try:
        partes = urlsplit(url)
    except ValueError:
        return None
    if partes.scheme.lower() not in _ESQUEMAS_PERMITIDOS:
        return None
    host = partes.hostname or ""
    if not _DOMINIO.match(host):
        return None
    return url


def buscar_favorito(alvo: str, favoritos: dict[str, str]) -> tuple[str, str] | None:
    chave = normalizar_nome(alvo)
    for nome, url in favoritos.items():
        if normalizar_nome(nome) == chave:
            return nome, url
    return None


def resolver_url(alvo: str, favoritos: dict[str, str]) -> str | None:
    """Transforma 'youtube', 'github.com' ou 'https://x.com/y' numa URL segura."""
    alvo = alvo.strip()
    if not alvo:
        return None
    favorito = buscar_favorito(alvo, favoritos)
    if favorito is not None:
        return validar_url(favorito[1])
    if "://" not in alvo:
        alvo = f"https://{alvo}"
    return validar_url(alvo)


@skill("abrir_site")
def abrir_site(
    ctx: SkillContext,
    site: Annotated[
        str,
        Field(
            description="Nome de um site favorito (ex.: youtube) ou endereço (ex.: github.com).",
            min_length=1,
            max_length=300,
        ),
    ],
) -> SkillResult:
    """Abre um site no navegador padrão do usuário."""
    url = resolver_url(site, ctx.config.web.favoritos)
    if url is None:
        return SkillResult(False, f"'{site}' não parece um endereço de site válido.")
    webbrowser.open(url, new=2)
    favorito = buscar_favorito(site, ctx.config.web.favoritos)
    nome = favorito[0] if favorito else (urlsplit(url).hostname or url)
    return SkillResult(True, f"{nome} aberto no navegador", {"url": url})


@skill("pesquisar_web")
def pesquisar_web(
    ctx: SkillContext,
    termo: Annotated[str, Field(description="O que pesquisar.", min_length=1, max_length=200)],
    onde: Annotated[
        Literal["google", "youtube", "wikipedia"],
        Field(description="Onde pesquisar."),
    ] = "google",
) -> SkillResult:
    """Pesquisa um termo no Google, no YouTube ou na Wikipédia, no navegador padrão."""
    modelo = ctx.config.web.buscadores.get(onde)
    if not modelo:
        return SkillResult(False, f"Não tenho um buscador configurado para {onde}.")
    url = validar_url(modelo.format(termo=quote_plus(termo.strip())))
    if url is None:
        return SkillResult(False, f"O buscador configurado para {onde} é inválido.")
    webbrowser.open(url, new=2)
    return SkillResult(True, f"Pesquisa por '{termo}' aberta no {onde}", {"url": url})
