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
PASTA_MODELOS = RAIZ_PROJETO / "models"


class Segredos(BaseSettings):
    """Chaves lidas do `.env` (ou de variáveis de ambiente de mesmo nome)."""

    model_config = SettingsConfigDict(
        env_file=RAIZ_PROJETO / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    # Só os nomes declarados aqui são lidos do .env (extra="ignore").
    openrouter_api_key: SecretStr | None = None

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
    # Outras formas como o nome aparece na transcrição (ex.: se trocar o nome para
    # um que o Whisper escreve de vários jeitos). Servem para tirar o nome do começo
    # dos comandos.
    apelidos: list[str] = Field(default_factory=list)

    @property
    def chamadas(self) -> str:
        """Nome + apelidos + 'jarvis' (a palavra de ativação), separados por '|'."""
        return "|".join([self.nome, *self.apelidos, "jarvis"])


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
    # Fatos que você pediu para ele lembrar (vão no system prompt).
    max_fatos: int = Field(default=50, ge=0)
    banco: str = "data/jarvis.db"


class AppsCfg(BaseModel):
    # Nome falado → comando no PATH ou caminho de um executável/atalho.
    # O que não estiver aqui é procurado no Menu Iniciar (com busca aproximada).
    atalhos: dict[str, str] = Field(default_factory=dict)
    # Nome falado → nome do processo, para fechar apps.
    processos: dict[str, str] = Field(default_factory=dict)
    # 0 a 100: quão parecido o nome falado precisa ser do nome do app.
    similaridade_minima: int = Field(default=80, ge=50, le=100)


class ClimaCfg(BaseModel):
    cidade: str = "Içara"
    estado: str = "Santa Catarina"
    # Opcional: coordenadas exatas (senão, busca a cidade no Open-Meteo).
    latitude: float | None = None
    longitude: float | None = None


class VisaoCfg(BaseModel):
    # Provedor (de llm.provedores) usado para descrever a tela. Precisa aceitar imagens.
    provedor: str = "gemini"
    modelo: str = "gemini-3.5-flash"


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


class ModeloCodigoCfg(BaseModel):
    # Nome de um provedor de `llm.provedores` (usa a base_url e a chave dele).
    provedor: str
    modelo: str
    esforco_raciocinio: str | None = None


def _cerebro_padrao() -> list[ModeloCodigoCfg]:
    # Medido em nov/2026 escrevendo um módulo TypeScript + testes: o Qwen 3.8 do
    # Groq acertou tudo em 3,7 s. No Groq o limite por minuto é POR MODELO, então
    # programar não gasta a cota da conversa (gpt-oss).
    return [
        ModeloCodigoCfg(provedor="groq", modelo="qwen/qwen3.8-27b"),
        ModeloCodigoCfg(provedor="groq", modelo="openai/gpt-oss-120b", esforco_raciocinio="medium"),
        ModeloCodigoCfg(provedor="gemini", modelo="gemini-3.8-flash", esforco_raciocinio="low"),
    ]


def _agente_padrao() -> list[ModeloCodigoCfg]:
    # Medido em dez/2026 com 15 mil tokens de projeto + ferramentas: estes aceitam. Os do
    # Groq grátis recusam pelo tamanho (413) e ficam só para conversas curtas.
    return [
        ModeloCodigoCfg(provedor="gemini", modelo="gemini-4-hydrogen"),
        ModeloCodigoCfg(provedor="gemini", modelo="gemini-3.5-flash"),
        ModeloCodigoCfg(provedor="gemini", modelo="gemini-3.5-flash-lite"),
        ModeloCodigoCfg(provedor="gemini", modelo="gemini-3.1-flash-lite"),
        ModeloCodigoCfg(provedor="gemini", modelo="gemini-3.8-flash"),
        ModeloCodigoCfg(provedor="groq", modelo="qwen/qwen3.8-27b"),
        ModeloCodigoCfg(provedor="groq", modelo="openai/gpt-oss-120b", esforco_raciocinio="medium"),
    ]


class ProgramacaoCfg(BaseModel):
    # Agente do Brakion CODE: modelos em ordem, e quantas rodadas de ferramentas por pedido.
    agente: list[ModeloCodigoCfg] = Field(default_factory=_agente_padrao)
    max_rodadas_agente: int = Field(default=60, ge=4, le=200)
    # Teto do histórico de ferramentas mandado a cada rodada (o mais antigo é resumido).
    max_contexto_agente_chars: int = Field(default=160_000, ge=20_000, le=1_000_000)
    # Modelos que escrevem, revisam e corrigem código, em ordem de tentativa.
    cerebro: list[ModeloCodigoCfg] = Field(default_factory=_cerebro_padrao)
    # Teto do contexto do projeto mandado junto (estrutura, dependências, arquivos).
    max_contexto_chars: int = Field(default=12000, ge=1000, le=200000)
    timeout_codigo_s: int = Field(default=120, ge=10, le=600)
    # Onde procurar projetos (pastas com .git, package.json, pyproject.toml...).
    pastas_projetos: list[str] = Field(
        default_factory=lambda: [
            "~/Desktop",
            "~/Documents",
            "~/Documents/GitHub",
            "~/source/repos",
            "~/projetos",
        ]
    )
    # Quantos níveis abaixo de cada pasta procurar (3 acha Desktop/App/frontend).
    profundidade: int = Field(default=3, ge=1, le=5)
    # Código escrito sem projeto definido vai para cá.
    pasta_rascunhos: str = "~/Documents/Jarvis/rascunhos"
    # Lista FECHADA de programas que o Jarvis pode chamar. O LLM nunca manda um
    # comando: ele escolhe uma tarefa, e o comando é montado pelo próprio Jarvis
    # a partir do git ou dos scripts do projeto. Programa fora desta lista é recusado.
    programas_permitidos: list[str] = Field(default_factory=lambda: ["git", "npm", "uv", "python"])
    # Tempo máximo de uma tarefa (testes, build). Servidores abrem num terminal próprio.
    timeout_tarefa_s: int = Field(default=180, ge=10, le=1800)
    # Extensões que o Jarvis pode criar. Scripts que o Windows executa com dois
    # cliques (.bat, .cmd, .ps1, .vbs...) ficam de fora de propósito.
    extensoes_codigo: list[str] = Field(
        default_factory=lambda: [
            ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".css", ".scss", ".json",
            ".md", ".txt", ".sql", ".yaml", ".yml", ".toml", ".java", ".kt", ".c", ".cpp",
            ".h", ".cs", ".go", ".rs", ".php", ".rb", ".swift", ".dart", ".lua", ".csv",
        ]
    )  # fmt: skip


class AudioCfg(BaseModel):
    # Parte do nome do dispositivo (veja --listar-dispositivos). None = padrão do Windows.
    microfone: str | None = None
    alto_falante: str | None = None
    # Bipe curto avisando que começou a ouvir.
    bipe: bool = True


class VADCfg(BaseModel):
    # Probabilidade mínima (0 a 1) para considerar um trecho como fala.
    limiar: float = Field(default=0.5, gt=0, lt=1)
    # Silêncio depois da fala que encerra a frase.
    silencio_fim_ms: int = 800
    # Fala mínima para valer (filtra cliques e tosses curtas).
    fala_minima_ms: int = 150
    # Quanto esperar você começar a falar depois do atalho.
    espera_inicio_s: float = 6.0
    max_frase_s: float = 20.0
    # Áudio guardado de ANTES de a fala ser detectada, para não comer a primeira sílaba.
    pre_roll_ms: int = 300


class STTCfg(BaseModel):
    # "local": Whisper no PC (nada sai do computador). "groq": Whisper large-v3-turbo do
    # Groq (grátis, ~0,3-0,9 s, acerta mais nomes), com o Whisper do PC de reserva.
    motor: str = "local"
    provedor_nuvem: str = "groq"  # empresta base_url e chave de llm.provedores
    modelo_nuvem: str = "whisper-large-v3-turbo"
    timeout_nuvem_s: float = Field(default=5.0, gt=0, le=30)
    # Palavras que você costuma dizer (nomes de projetos, cidades): viram dica para o Whisper.
    vocabulario: list[str] = Field(default_factory=list)
    modelo: str = "small"
    dispositivo: str = "cpu"
    computacao: str = "int8"
    idioma: str = "pt"
    # 1 = busca gulosa: bem mais rápido, com perda pequena de precisão em frases curtas.
    beam_size: int = Field(default=1, ge=1)
    # 0 = o CTranslate2 escolhe.
    threads: int = 0


class EfeitoCfg(BaseModel):
    """Efeito que dá o timbre de "IA mordomo" à voz. Tudo em 0 = voz pura."""

    ativo: bool = True
    # Reverberação curta de sala (0 a 1).
    reverb: float = Field(default=0.10, ge=0, le=1)
    # Leve duplicação modulada (chorus); é o que soa "sintético".
    chorus: float = Field(default=0.18, ge=0, le=1)
    # Realce de agudos em dB (presença/brilho).
    brilho_db: float = Field(default=2.0, ge=0, le=12)


class TTSCfg(BaseModel):
    # Motor principal: "kokoro" (local, grátis, sem internet) ou "edge" (Microsoft, online).
    # Kokoro → reserva edge-tts; edge → reserva Piper.
    motor: str = "kokoro"
    # Kokoro: voz e velocidade (pm_santa e pm_alex são as masculinas brasileiras;
    # vale misturar vozes com "pm_santa*0.6+bm_george*0.4").
    voz_kokoro: str = "pm_santa"
    velocidade_kokoro: float = Field(default=1.0, ge=0.5, le=2.0)
    # edge-tts: usado como principal ou como reserva do Kokoro.
    voz: str = "pt-BR-AntonioNeural"
    velocidade: str = "+0%"
    tom: str = "+0Hz"
    efeito: EfeitoCfg = Field(default_factory=lambda: EfeitoCfg(ativo=False))
    # Voz do Piper (reserva quando o principal é o edge-tts e falta internet).
    voz_offline: str = "pt_BR-faber-medium"
    # Tempo máximo esperando o motor principal antes de usar a reserva.
    timeout_online_s: float = 6.0


class WakeWordCfg(BaseModel):
    ativo: bool = True
    # Modelo pré-treinado do openWakeWord (frase: "hey Jarvis").
    modelo: str = "hey_jarvis"
    # Como a frase de ativação é dita (aparece nas mensagens). Muda junto com o modelo.
    frase: str = "Hey Jarvis"
    # Nota mínima (0 a 1). Calibre com: python -m jarvis --testar-wake-word
    limiar: float = Field(default=0.5, gt=0, lt=1)


class BargeInCfg(BaseModel):
    """Interromper o Jarvis falando por cima dele."""

    # Pela voz (VAD) com portão de eco: só vale fala mais alta que o eco previsto
    # da própria voz do Jarvis nos alto-falantes.
    vad: bool = True
    # Dizer a wake word ("Hey Jarvis") durante a fala também interrompe.
    palavra: bool = True
    margem_db: float = 6.0
    fala_minima_ms: int = 250
    limiar_vad: float = Field(default=0.7, gt=0, lt=1)
    # Energia mínima absoluta (RMS) para contar como alguém falando.
    piso_rms: float = 0.003


class AtalhosCfg(BaseModel):
    falar: str = "ctrl+alt+j"
    # ATIVO → DORMINDO; DORMINDO/DESLIGADO → ATIVO.
    ativacao: str = "ctrl+alt+k"
    # Mostra/esconde o HUD.
    hud: str = "ctrl+alt+h"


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
    apps: AppsCfg = Field(default_factory=AppsCfg)
    clima: ClimaCfg = Field(default_factory=ClimaCfg)
    visao: VisaoCfg = Field(default_factory=VisaoCfg)
    programacao: ProgramacaoCfg = Field(default_factory=ProgramacaoCfg)
    # Não perturbe: sem falas por conta própria (lembretes viram só notificação)
    # e sem wake word; o atalho continua funcionando.
    nao_perturbe: bool = False
    audio: AudioCfg = Field(default_factory=AudioCfg)
    vad: VADCfg = Field(default_factory=VADCfg)
    stt: STTCfg = Field(default_factory=STTCfg)
    tts: TTSCfg = Field(default_factory=TTSCfg)
    wake_word: WakeWordCfg = Field(default_factory=WakeWordCfg)
    barge_in: BargeInCfg = Field(default_factory=BargeInCfg)
    atalhos: AtalhosCfg = Field(default_factory=AtalhosCfg)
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
