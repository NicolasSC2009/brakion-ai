"""Monta a cadeia de LLMs a partir da configuração."""

from __future__ import annotations

import logging

from jarvis.brain.llm import LLMComFallback
from jarvis.brain.openai_compat import ProvedorOpenAICompat
from jarvis.config import Config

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
                timeout_s=cfg.llm.timeout_s,
            )
        )
    return LLMComFallback(provedores, max_tentativas=cfg.llm.max_tentativas)
