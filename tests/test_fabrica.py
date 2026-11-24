from __future__ import annotations

from jarvis.brain.fabrica import criar_llm, provedor_para_aquecer, url_api_nativa_ollama
from jarvis.config import CONFIG_PADRAO, Segredos, carregar_config


def _cfg(**chaves: str):
    return carregar_config(CONFIG_PADRAO, segredos=Segredos(_env_file=None, **chaves))


def test_url_api_nativa() -> None:
    assert (
        url_api_nativa_ollama("http://localhost:11434/v1") == "http://localhost:11434/api/generate"
    )
    assert url_api_nativa_ollama("http://pc:11434/v1/") == "http://pc:11434/api/generate"


def test_sem_chaves_so_ollama_e_aquece(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    cfg = _cfg()
    llm = criar_llm(cfg)
    assert llm.disponiveis() == ["ollama"]
    assert provedor_para_aquecer(cfg, llm) is cfg.llm.provedores["ollama"]


def test_com_groq_nao_aquece_ollama(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    cfg = _cfg(groq_api_key="gsk_teste")
    llm = criar_llm(cfg)
    assert llm.disponiveis() == ["groq", "ollama"]
    assert provedor_para_aquecer(cfg, llm) is None


def test_timeout_por_provedor(monkeypatch) -> None:
    cfg = _cfg(groq_api_key="gsk_teste")
    llm = criar_llm(cfg)
    timeouts = {p.nome: p._cliente.timeout for p in llm.provedores}
    assert timeouts["groq"] == cfg.llm.timeout_s
    assert timeouts["ollama"] == 120
