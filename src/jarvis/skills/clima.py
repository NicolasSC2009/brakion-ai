"""Clima pelo Open-Meteo (gratuito, sem chave).

A resposta já sai pronta para ser falada: números redondos, sem símbolos.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any, Literal

import httpx
from pydantic import Field

from jarvis.config import ClimaCfg
from jarvis.skills.base import SkillContext, SkillResult, skill
from jarvis.skills.web import normalizar_nome

log = logging.getLogger(__name__)

URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
URL_GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"

# Códigos WMO usados pelo Open-Meteo.
_CONDICOES = {
    0: "céu limpo",
    1: "céu quase limpo",
    2: "céu parcialmente nublado",
    3: "céu encoberto",
    45: "neblina",
    48: "neblina com geada",
    51: "garoa fraca",
    53: "garoa",
    55: "garoa forte",
    56: "garoa congelante",
    57: "garoa congelante forte",
    61: "chuva fraca",
    63: "chuva",
    65: "chuva forte",
    66: "chuva congelante",
    67: "chuva congelante forte",
    71: "neve fraca",
    73: "neve",
    75: "neve forte",
    77: "granizo fino",
    80: "pancadas de chuva fracas",
    81: "pancadas de chuva",
    82: "pancadas de chuva fortes",
    85: "pancadas de neve",
    86: "pancadas de neve fortes",
    95: "trovoadas",
    96: "trovoadas com granizo",
    99: "trovoadas com granizo forte",
}

_cache_coordenadas: dict[str, tuple[float, float, str]] = {}


def condicao(codigo: int | None) -> str:
    return _CONDICOES.get(int(codigo or 0), "tempo indefinido")


def montar_frase(local: str, dados: dict[str, Any], quando: str) -> str:
    """Texto falável a partir da resposta do Open-Meteo. Separado para testar."""
    diario = dados["daily"]
    indice = 1 if quando == "amanha" else 0
    maxima = round(diario["temperature_2m_max"][indice])
    minima = round(diario["temperature_2m_min"][indice])
    chuva = diario.get("precipitation_probability_max", [None, None])[indice]
    texto_chuva = f", com {chuva}% de chance de chuva" if chuva is not None else ""
    previsao = f"máxima de {maxima} e mínima de {minima} graus{texto_chuva}"

    if quando == "amanha":
        return f"Amanhã em {local}: {condicao(diario['weather_code'][1])}, {previsao}"
    atual = dados["current"]
    temperatura = round(atual["temperature_2m"])
    sensacao = round(atual["apparent_temperature"])
    frase = f"Em {local} agora faz {temperatura} graus, {condicao(atual['weather_code'])}"
    if abs(sensacao - temperatura) >= 3:
        frase += f", com sensação de {sensacao}"
    return f"{frase}. Hoje, {previsao}"


async def _coordenadas(cidade: str, cfg: ClimaCfg) -> tuple[float, float, str]:
    if (
        normalizar_nome(cidade) == normalizar_nome(cfg.cidade)
        and cfg.latitude is not None
        and cfg.longitude is not None
    ):
        return cfg.latitude, cfg.longitude, cfg.cidade
    chave = normalizar_nome(cidade)
    if chave in _cache_coordenadas:
        return _cache_coordenadas[chave]
    async with httpx.AsyncClient(timeout=8) as cliente:
        resposta = await cliente.get(
            URL_GEOCODING, params={"name": cidade, "count": 5, "language": "pt", "format": "json"}
        )
        resposta.raise_for_status()
    resultados = resposta.json().get("results") or []
    if not resultados:
        raise LookupError(cidade)
    # Prefere o Brasil e, se for a cidade padrão, o estado configurado.
    resultados.sort(key=lambda r: (r.get("country_code") != "BR", r.get("admin1") != cfg.estado))
    r = resultados[0]
    valor = (float(r["latitude"]), float(r["longitude"]), str(r["name"]))
    _cache_coordenadas[chave] = valor
    return valor


@skill("clima")
async def clima(
    ctx: SkillContext,
    cidade: Annotated[
        str | None, Field(description="Cidade; vazio = a cidade padrão do usuário.", max_length=80)
    ] = None,
    quando: Annotated[
        Literal["agora", "amanha"], Field(description="'agora' inclui a previsão de hoje.")
    ] = "agora",
) -> SkillResult:
    """Informa o clima atual e a previsão de hoje ou de amanhã."""
    cfg = ctx.config.clima
    alvo = cidade or cfg.cidade
    try:
        latitude, longitude, local = await _coordenadas(alvo, cfg)
        async with httpx.AsyncClient(timeout=8) as cliente:
            resposta = await cliente.get(
                URL_PREVISAO,
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "current": "temperature_2m,apparent_temperature,weather_code",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max",
                    "timezone": "auto",
                    "forecast_days": 2,
                },
            )
            resposta.raise_for_status()
        return SkillResult(True, montar_frase(local, resposta.json(), quando))
    except LookupError:
        return SkillResult(False, f"Não encontrei a cidade {alvo}.")
    except (httpx.HTTPError, KeyError, ValueError) as erro:
        log.warning("Clima indisponível: %s", type(erro).__name__)
        return SkillResult(
            False, "Não consegui consultar o clima agora. Talvez esteja sem internet."
        )
