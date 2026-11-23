from __future__ import annotations

from datetime import datetime

import pytest

from jarvis.skills import web
from jarvis.skills.base import SkillContext
from jarvis.skills.info import formatar_data, formatar_hora
from jarvis.skills.registry import REGISTRO


@pytest.mark.parametrize(
    ("h", "m", "esperado"),
    [
        (14, 35, "São 14 horas e 35 minutos"),
        (14, 0, "São 14 horas"),
        (1, 5, "É 1 hora e 5 minutos"),
        (12, 0, "É meio-dia"),
        (12, 1, "É meio-dia e 1 minuto"),
        (0, 0, "É meia-noite"),
        (0, 30, "É meia-noite e 30 minutos"),
    ],
)
def test_formatar_hora(h: int, m: int, esperado: str) -> None:
    assert formatar_hora(datetime(2026, 1, 1, h, m)) == esperado


def test_formatar_data() -> None:
    assert formatar_data(datetime(2026, 11, 23)) == "Hoje é segunda-feira, 23 de novembro de 2026"
    assert formatar_data(datetime(2026, 3, 1)) == "Hoje é domingo, 1º de março de 2026"


async def test_skill_hora_usa_relogio_injetado(cfg, agora_fixo) -> None:
    ctx = SkillContext(cfg, agora=lambda: agora_fixo)
    resultado = await REGISTRO.executar("hora_atual", {}, ctx)
    assert resultado.ok
    assert resultado.mensagem == "São 14 horas e 35 minutos"
    assert resultado.dados == {"hora": "14:35"}


@pytest.mark.parametrize(
    ("url", "valida"),
    [
        ("https://github.com", True),
        ("http://pt.wikipedia.org/wiki/Içara", True),
        ("https://www.youtube.com/watch?v=abc", True),
        ("file:///C:/Windows/System32/cmd.exe", False),
        ("javascript:alert(1)", False),
        ("https://localhost:8080", False),
        ("https://192.168.0.1", False),
        ("https://exemplo com espaço.com", False),
        ("ftp://exemplo.com", False),
        ("https://-ruim.com", False),
    ],
)
def test_validar_url(url: str, valida: bool) -> None:
    assert (web.validar_url(url) is not None) is valida


def test_resolver_url() -> None:
    fav = {"YouTube": "https://www.youtube.com"}
    assert web.resolver_url("youtube", fav) == "https://www.youtube.com"
    assert web.resolver_url("  YOUTUBE ", fav) == "https://www.youtube.com"
    assert web.resolver_url("github.com", fav) == "https://github.com"
    assert web.resolver_url("g1", fav) is None
    assert web.resolver_url("C:\\Windows", fav) is None
    assert web.resolver_url("", fav) is None


@pytest.fixture
def navegador(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    abertas: list[str] = []
    monkeypatch.setattr(web.webbrowser, "open", lambda url, new=0: abertas.append(url))
    return abertas


async def test_abrir_site_favorito(cfg, navegador: list[str]) -> None:
    resultado = await REGISTRO.executar("abrir_site", {"site": "YouTube"}, SkillContext(cfg))
    assert resultado.ok
    assert navegador == ["https://www.youtube.com"]
    assert "youtube" in resultado.mensagem


async def test_abrir_site_invalido_nao_abre_nada(cfg, navegador: list[str]) -> None:
    resultado = await REGISTRO.executar(
        "abrir_site", {"site": "file:///C:/segredo.txt"}, SkillContext(cfg)
    )
    assert not resultado.ok
    assert navegador == []


async def test_pesquisar_web_codifica_termo(cfg, navegador: list[str]) -> None:
    resultado = await REGISTRO.executar(
        "pesquisar_web", {"termo": "clima em Içara & região", "onde": "google"}, SkillContext(cfg)
    )
    assert resultado.ok
    assert navegador == ["https://www.google.com/search?q=clima+em+I%C3%A7ara+%26+regi%C3%A3o"]


async def test_pesquisar_web_rejeita_buscador_fora_da_lista(cfg, navegador: list[str]) -> None:
    resultado = await REGISTRO.executar(
        "pesquisar_web", {"termo": "x", "onde": "bing"}, SkillContext(cfg)
    )
    assert not resultado.ok
    assert navegador == []
