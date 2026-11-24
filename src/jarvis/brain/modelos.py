"""Lista os modelos que cada provedor oferece para a sua conta.

Útil porque os provedores aposentam modelos com frequência (nos testes da
F1, tanto o `llama-3.3-70b-versatile` do Groq quanto o `gemini-2.5-flash`
já tinham saído do ar). Quando um modelo some, a API devolve 404 e o log
mostra `NotFoundError`; aí é só rodar `--listar-modelos` e trocar no config.
"""

from __future__ import annotations

import httpx

from jarvis.config import Config


def listar_modelos(cfg: Config) -> dict[str, list[str] | str]:
    """Devolve, por provedor, a lista de ids de modelo ou uma mensagem de erro."""
    resultado: dict[str, list[str] | str] = {}
    for nome in cfg.llm.ordem:
        p = cfg.llm.provedores.get(nome)
        if p is None:
            continue
        chave = cfg.segredos.chave(p.chave_env)
        if p.chave_env and not chave:
            resultado[nome] = "sem chave no .env"
            continue
        cabecalhos = {"Authorization": f"Bearer {chave}"} if chave else {}
        try:
            resposta = httpx.get(f"{p.base_url.rstrip('/')}/models", headers=cabecalhos, timeout=20)
            resposta.raise_for_status()
            ids = [m["id"].removeprefix("models/") for m in resposta.json().get("data", [])]
            resultado[nome] = sorted(ids)
        except httpx.HTTPStatusError as erro:
            resultado[nome] = f"HTTP {erro.response.status_code}"
        except httpx.HTTPError as erro:
            resultado[nome] = f"inacessível ({type(erro).__name__})"
    return resultado
