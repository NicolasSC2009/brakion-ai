"""Notícias recentes pelo feed RSS do Google Notícias (gratuito, sem chave, em português).

O LLM não sabe nada do que aconteceu depois do treino dele nem acessa a
internet sozinho. Esta skill traz as manchetes de agora, por seção (mundo,
Brasil, esportes...) ou por assunto ("Criciúma", "eleições"), e o LLM resume.
Só o texto do assunto vai para o Google (como numa busca comum).
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Annotated, Literal
from urllib.parse import quote_plus

import httpx
from pydantic import Field

from jarvis.skills.base import SkillContext, SkillResult, skill

log = logging.getLogger(__name__)

_REGIAO = "hl=pt-BR&gl=BR&ceid=BR:pt-419"
_BASE = "https://news.google.com/rss"
SECOES = {
    "principais": f"{_BASE}?{_REGIAO}",
    "mundo": f"{_BASE}/headlines/section/topic/WORLD?{_REGIAO}",
    "brasil": f"{_BASE}/headlines/section/topic/NATION?{_REGIAO}",
    "esportes": f"{_BASE}/headlines/section/topic/SPORTS?{_REGIAO}",
    "tecnologia": f"{_BASE}/headlines/section/topic/TECHNOLOGY?{_REGIAO}",
    "economia": f"{_BASE}/headlines/section/topic/BUSINESS?{_REGIAO}",
    "ciencia": f"{_BASE}/headlines/section/topic/SCIENCE?{_REGIAO}",
    "saude": f"{_BASE}/headlines/section/topic/HEALTH?{_REGIAO}",
    "entretenimento": f"{_BASE}/headlines/section/topic/ENTERTAINMENT?{_REGIAO}",
}
Secao = Literal[
    "principais",
    "mundo",
    "brasil",
    "esportes",
    "tecnologia",
    "economia",
    "ciencia",
    "saude",
    "entretenimento",
]


@dataclass(frozen=True)
class Manchete:
    titulo: str
    fonte: str
    publicada: datetime | None


def url_do_feed(secao: str, assunto: str | None) -> str:
    if assunto:
        return f"{_BASE}/search?q={quote_plus(assunto)}&{_REGIAO}"
    return SECOES.get(secao, SECOES["principais"])


def ler_feed(xml: bytes, limite: int) -> list[Manchete]:
    """Extrai as manchetes do RSS. O título vem como 'Manchete - Fonte'."""
    raiz = ET.fromstring(xml)
    manchetes: list[Manchete] = []
    vistos: set[str] = set()
    for item in raiz.findall("./channel/item"):
        bruto = (item.findtext("title") or "").strip()
        titulo, _, fonte = bruto.rpartition(" - ")
        if not titulo:
            titulo, fonte = bruto, ""
        chave = titulo.casefold()
        if not titulo or chave in vistos:
            continue
        vistos.add(chave)
        try:
            publicada = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            publicada = None
        manchetes.append(Manchete(titulo, fonte, publicada))
        if len(manchetes) >= limite:
            break
    return manchetes


def ha_quanto_tempo(publicada: datetime | None, agora: datetime) -> str:
    if publicada is None:
        return ""
    horas = (agora - publicada).total_seconds() / 3600
    if horas < 1:
        return "há menos de uma hora"
    if horas < 24:
        return f"há {int(horas)} hora{'s' if int(horas) > 1 else ''}"
    dias = int(horas // 24)
    return f"há {dias} dia{'s' if dias > 1 else ''}"


@skill("noticias")
async def noticias(
    ctx: SkillContext,
    assunto: Annotated[
        str | None,
        Field(
            description="Assunto para buscar (ex.: 'Criciúma', 'eleições nos EUA'). "
            "Vazio = manchetes da seção.",
            max_length=100,
        ),
    ] = None,
    secao: Annotated[Secao, Field(description="Seção, quando não há assunto.")] = "principais",
    quantidade: Annotated[int, Field(ge=1, le=8)] = 5,
) -> SkillResult:
    """Manchetes recentes (Google Notícias): por seção (mundo, Brasil, esportes...) ou por assunto,
    incluindo resultados do time do usuário. Use para qualquer acontecimento recente."""
    url = url_do_feed(secao, assunto)
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as cliente:
            resposta = await cliente.get(url)
            resposta.raise_for_status()
        manchetes = ler_feed(resposta.content, quantidade)
    except (httpx.HTTPError, ET.ParseError) as erro:
        log.warning("Notícias indisponíveis: %s", type(erro).__name__)
        return SkillResult(
            False, "Não consegui buscar as notícias agora. Talvez esteja sem internet."
        )
    if not manchetes:
        return SkillResult(
            False,
            f"Não achei notícias recentes sobre {assunto}." if assunto else "Sem manchetes agora.",
        )
    agora = datetime.now(UTC)
    itens = [
        {"titulo": m.titulo, "fonte": m.fonte, "quando": ha_quanto_tempo(m.publicada, agora)}
        for m in manchetes
    ]
    texto = ". ".join(m.titulo.rstrip(".") for m in manchetes)
    return SkillResult(True, texto, {"manchetes": itens})
