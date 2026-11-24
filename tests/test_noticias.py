"""Notícias pelo RSS do Google Notícias (sem rede: o feed é um XML de exemplo)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from jarvis.brain import roteador
from jarvis.core.intents import IntentLocal, detectar_intent
from jarvis.skills.noticias import ha_quanto_tempo, ler_feed, url_do_feed
from jarvis.skills.registry import REGISTRO

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss><channel>
<item><title>Crici\xc3\xbama vence Fortaleza na S\xc3\xa9rie B - CNN Brasil</title>
  <pubDate>Sun, 22 Nov 2026 21:31:46 GMT</pubDate></item>
<item><title>Crici\xc3\xbama vence Fortaleza na S\xc3\xa9rie B - UOL</title>
  <pubDate>Sun, 22 Nov 2026 21:07:36 GMT</pubDate></item>
<item><title>Manchete sem fonte</title><pubDate>data ruim</pubDate></item>
<item><title>Terceira - G1</title><pubDate>Mon, 23 Nov 2026 03:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_ler_feed_separa_fonte_e_tira_repetidas() -> None:
    manchetes = ler_feed(FEED, limite=5)
    assert [m.titulo for m in manchetes] == [
        "Criciúma vence Fortaleza na Série B",
        "Manchete sem fonte",
        "Terceira",
    ]
    assert manchetes[0].fonte == "CNN Brasil"
    assert manchetes[1].publicada is None
    assert len(ler_feed(FEED, limite=1)) == 1


def test_urls_do_feed() -> None:
    assert "topic/WORLD" in url_do_feed("mundo", None)
    assert "search?q=Crici%C3%BAma+futebol" in url_do_feed("principais", "Criciúma futebol")
    assert url_do_feed("inexistente", None) == url_do_feed("principais", None)


def test_ha_quanto_tempo() -> None:
    agora = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
    assert (
        ha_quanto_tempo(datetime(2026, 11, 24, 11, 30, tzinfo=UTC), agora) == "há menos de uma hora"
    )
    assert ha_quanto_tempo(datetime(2026, 11, 24, 9, 0, tzinfo=UTC), agora) == "há 3 horas"
    assert ha_quanto_tempo(datetime(2026, 11, 22, 12, 0, tzinfo=UTC), agora) == "há 2 dias"
    assert ha_quanto_tempo(None, agora) == ""


@pytest.mark.parametrize(
    ("frase", "secao"),
    [
        ("Quais as principais notícias do mundo?", "mundo"),
        ("quais são as principais notícias", "principais"),
        ("me conta as notícias de hoje", "principais"),
        ("notícias de esportes", "esportes"),
    ],
)
def test_atalho_local_de_noticias(frase: str, secao: str) -> None:
    assert detectar_intent(frase, {}) == IntentLocal("noticias", {"secao": secao})


@pytest.mark.parametrize(
    "frase",
    ["como foi o último jogo do meu time?", "o que aconteceu nas eleições?", "o Criciúma ganhou?"],
)
def test_roteador_oferece_noticias(frase: str) -> None:
    skills, _ = roteador.selecionar(frase, REGISTRO.listar())
    assert "noticias" in {s.nome for s in skills}
