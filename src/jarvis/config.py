"""Carrega a configuração: segredos do `.env` e todo o resto do `config.yaml`.

A separação existe para que o `config.yaml` possa ir para o git sem risco:
qualquer coisa que dê acesso a uma conta fica só no `.env`.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ_PROJETO = Path(__file__).resolve().parents[2]
CONFIG_PADRAO = RAIZ_PROJETO / "config.yaml"


class Segredos(BaseSettings):
    """Chaves lidas do `.env` (ou de variáveis de ambiente de mesmo nome)."""

    model_config = SettingsConfigDict(
        env_file=RAIZ_PROJETO / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

    def chave(self, nome_env: str | None) -> str | None:
        """Devolve o valor da chave pelo nome da variável (ex.: `GROQ_API_KEY`).

        Valor vazio no `.env` conta como ausente, para que o provedor seja pulado.
        """
        if not nome_env:
            return None
        valor = getattr(self, nome_env.lower(), None)
        if valor is None:
            return None
        texto = valor.get_secret_value().strip()
        return texto or None


class AssistenteCfg(BaseModel):
    nome: str = "Jarvis"
    tratamento: str = "senhor"


class ProvedorCfg(BaseModel):
    base_url: str
    modelo: str
    # Nome da variável do .env com a chave. None = provedor local sem chave (Ollama).
    chave_env: str | None = None
    # Sobrescreve llm.timeout_s só para este provedor (o Ollama precisa de mais
    # tempo na primeira chamada, enquanto carrega o modelo na VRAM).
    timeout_s: float | None = None
    # Quanto o modelo "pensa" antes de responder (reasoning_effort): low/medium/high.
    # None = não envia o parâmetro (para modelos que não têm raciocínio).
    esforco_raciocinio: str | None = None
    # Só Ollama: carrega o modelo ao iniciar o Jarvis se ele for o primeiro da fila.
    aquecer: bool = False
    # Só Ollama: quanto tempo o modelo fica na VRAM depois da última conversa.
    manter_carregado: str = "30m"


class LLMCfg(BaseModel):
    ordem: list[str] = Field(default_factory=lambda: ["groq", "gemini", "ollama"])
    provedores: dict[str, ProvedorCfg] = Field(default_factory=dict)
    temperatura: float = 0.6
    timeout_s: float = 20
    max_tentativas: int = Field(default=2, ge=1)
    max_rodadas_tools: int = Field(default=4, ge=1)


class MemoriaCfg(BaseModel):
    max_trocas: int = Field(default=10, ge=0)


class IntentsCfg(BaseModel):
    ativo: bool = True


class WebCfg(BaseModel):
    favoritos: dict[str, str] = Field(default_factory=dict)
    buscadores: dict[str, str] = Field(
        default_factory=lambda: {
            "google": "https://www.google.com/search?q={termo}",
            "youtube": "https://www.youtube.com/results?search_query={termo}",
            "wikipedia": "https://pt.wikipedia.org/w/index.php?search={termo}",
        }
    )


class LogCfg(BaseModel):
    nivel: str = "INFO"
    pasta: str = "logs"
    gravar_transcricoes: bool = False


class Config(BaseModel):
    assistente: AssistenteCfg = Field(default_factory=AssistenteCfg)
    llm: LLMCfg = Field(default_factory=LLMCfg)
    memoria: MemoriaCfg = Field(default_factory=MemoriaCfg)
    intents_locais: IntentsCfg = Field(default_factory=IntentsCfg)
    web: WebCfg = Field(default_factory=WebCfg)
    log: LogCfg = Field(default_factory=LogCfg)
    # exclude=True: os segredos nunca aparecem num model_dump()/log da config.
    segredos: Segredos = Field(default_factory=Segredos, exclude=True, repr=False)


def carregar_config(caminho: Path | None = None, segredos: Segredos | None = None) -> Config:
    """Lê o `config.yaml` e junta com os segredos do `.env`.

    `segredos` pode ser injetado nos testes para não depender do `.env` real.
    """
    caminho = caminho or CONFIG_PADRAO
    dados: dict = {}
    if caminho.exists():
        with caminho.open(encoding="utf-8") as arquivo:
            dados = yaml.safe_load(arquivo) or {}
    cfg = Config.model_validate(dados)
    cfg.segredos = segredos if segredos is not None else Segredos()
    return cfg
