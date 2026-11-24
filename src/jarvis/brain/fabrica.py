"""Monta a cadeia de LLMs a partir da configuração e aquece o Ollama."""

from __future__ import annotations

import logging

import httpx

from jarvis.brain.llm import LLMComFallback
from jarvis.brain.openai_compat import ProvedorOpenAICompat
from jarvis.config import Config, ProvedorCfg

log = logging.getLogger(__name__)


def criar_llm(cfg: Config) -> LLMComFallback:
    provedores = []
    for nome in cfg.llm.ordem:
        p = cfg.llm.provedores.get(nome)
        if p is None:
            log.warning("Provedor '%s' está na ordem mas não foi configurado", nome)
            continue
        provedores.append(
            ProvedorOpenAICompat(
                nome=nome,
                base_url=p.base_url,
                modelo=p.modelo,
                api_key=cfg.segredos.chave(p.chave_env),
                precisa_chave=p.chave_env is not None,
                temperatura=cfg.llm.temperatura,
                timeout_s=p.timeout_s or cfg.llm.timeout_s,
                esforco_raciocinio=p.esforco_raciocinio,
            )
        )
    return LLMComFallback(provedores, max_tentativas=cfg.llm.max_tentativas)


def provedor_para_aquecer(cfg: Config, llm: LLMComFallback) -> ProvedorCfg | None:
    """Devolve a config do Ollama se ele for o primeiro provedor disponível.

    Só aquecemos nesse caso: com Groq/Gemini funcionando, carregar o modelo
    local ocuparia ~5 GB de VRAM à toa (e ela faz falta nos jogos).
    """
    disponiveis = llm.disponiveis()
    if not disponiveis:
        return None
    primeiro = cfg.llm.provedores.get(disponiveis[0])
    if primeiro is None or not primeiro.aquecer or primeiro.chave_env is not None:
        return None
    return primeiro


def url_api_nativa_ollama(base_url: str) -> str:
    """`http://localhost:11434/v1` → `http://localhost:11434/api/generate`."""
    raiz = base_url.rstrip("/")
    if raiz.endswith("/v1"):
        raiz = raiz[: -len("/v1")]
    return f"{raiz}/api/generate"


async def aquecer_ollama(p: ProvedorCfg) -> None:
    """Carrega o modelo na VRAM sem gerar texto.

    A API compatível com OpenAI não tem como só carregar o modelo, então
    usamos a API nativa: um /api/generate sem prompt apenas carrega e mantém
    o modelo pelo tempo de `keep_alive`.
    """
    url = url_api_nativa_ollama(p.base_url)
    try:
        async with httpx.AsyncClient(timeout=p.timeout_s or 120) as cliente:
            resposta = await cliente.post(
                url, json={"model": p.modelo, "keep_alive": p.manter_carregado}
            )
            resposta.raise_for_status()
        log.info("Ollama aquecido: %s", p.modelo)
    except httpx.HTTPError as erro:
        # Não é fatal: a primeira pergunta só vai demorar mais.
        log.warning("Não consegui aquecer o Ollama: %s", type(erro).__name__)
