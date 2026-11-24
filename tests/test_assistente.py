from __future__ import annotations

import json

import pytest

from jarvis.brain.llm import (
    ChamadasFerramenta,
    LLMComFallback,
    LLMErroDefinitivo,
    TextoParcial,
    ToolCall,
)
from jarvis.brain.memory import MemoriaCurta
from jarvis.brain.prompt import montar_prompt_sistema
from jarvis.config import carregar_config
from jarvis.core.assistant import Assistente
from jarvis.core.phrases import DivisorFrases
from jarvis.core.state import Estado
from jarvis.skills import web
from jarvis.skills.registry import REGISTRO
from tests.conftest import ProvedorFalso, sem_espera


@pytest.fixture
def navegador(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    abertas: list[str] = []
    monkeypatch.setattr(web.webbrowser, "open", lambda url, new=0: abertas.append(url))
    return abertas


def _assistente(cfg, provedor, agora_fixo) -> Assistente:
    llm = LLMComFallback([provedor], dormir=sem_espera)
    return Assistente(cfg, llm, agora=lambda: agora_fixo)


async def _resposta(assistente: Assistente, texto: str) -> str:
    return "".join([p async for p in assistente.responder(texto)])


async def test_intent_local_nao_chama_llm(cfg, agora_fixo) -> None:
    provedor = ProvedorFalso("a", [])
    assistente = _assistente(cfg, provedor, agora_fixo)
    assert await _resposta(assistente, "que horas são?") == "São 14 horas e 35 minutos, senhor."
    assert provedor.chamadas == []
    assert len(assistente.memoria) == 1
    assert assistente.estado == Estado.OCIOSO


async def test_intent_local_desligado_vai_para_o_llm(cfg, agora_fixo) -> None:
    cfg.intents_locais.ativo = False
    provedor = ProvedorFalso("a", [[TextoParcial("Agora são duas e trinta e cinco.")]])
    assistente = _assistente(cfg, provedor, agora_fixo)
    await _resposta(assistente, "que horas são?")
    assert len(provedor.chamadas) == 1


async def test_fluxo_com_tool_call(cfg, agora_fixo, navegador: list[str]) -> None:
    provedor = ProvedorFalso(
        "a",
        [
            [ChamadasFerramenta([ToolCall("c1", "abrir_site", '{"site": "github.com"}')])],
            [TextoParcial("Pronto, senhor. "), TextoParcial("GitHub aberto.")],
        ],
    )
    assistente = _assistente(cfg, provedor, agora_fixo)
    resposta = await _resposta(assistente, "abre aquele site de repositórios, o github ponto com")
    assert resposta == "Pronto, senhor. GitHub aberto."
    assert navegador == ["https://github.com"]

    # A segunda chamada ao LLM leva a tool call e o resultado dela.
    segunda = provedor.chamadas[1]
    assert segunda[0]["role"] == "system"
    assistente_msg, tool_msg = segunda[-2], segunda[-1]
    assert assistente_msg["tool_calls"][0]["function"]["name"] == "abrir_site"
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"
    assert json.loads(tool_msg["content"])["ok"] is True

    # Na memória fica só a pergunta e a resposta final (sem as entranhas da tool).
    assert assistente.memoria.mensagens() == [
        {"role": "user", "content": "abre aquele site de repositórios, o github ponto com"},
        {"role": "assistant", "content": "Pronto, senhor. GitHub aberto."},
    ]


async def test_tool_inexistente_nao_quebra(cfg, agora_fixo) -> None:
    provedor = ProvedorFalso(
        "a",
        [
            [ChamadasFerramenta([ToolCall("c1", "formatar_disco", "{}")])],
            [TextoParcial("Isso eu ainda não sei fazer, senhor.")],
        ],
    )
    assistente = _assistente(cfg, provedor, agora_fixo)
    resposta = await _resposta(assistente, "formata o disco C")
    assert "não sei" in resposta
    resultado = json.loads(provedor.chamadas[1][-1]["content"])
    assert resultado["ok"] is False


async def test_sem_llm_responde_com_desculpa_e_nao_grava_memoria(cfg, agora_fixo) -> None:
    provedor = ProvedorFalso("a", [LLMErroDefinitivo("401")])
    assistente = _assistente(cfg, provedor, agora_fixo)
    resposta = await _resposta(assistente, "me conta uma piada")
    assert resposta.startswith("Desculpe, senhor.")
    assert len(assistente.memoria) == 0


async def test_limite_de_rodadas_de_tools(cfg, agora_fixo) -> None:
    cfg.llm.max_rodadas_tools = 2
    loop = [ChamadasFerramenta([ToolCall("c", "hora_atual", "{}")])]
    provedor = ProvedorFalso("a", [loop, loop])
    assistente = _assistente(cfg, provedor, agora_fixo)
    resposta = await _resposta(assistente, "faz um loop")
    assert "repetir" in resposta
    assert len(provedor.chamadas) == 2


async def test_memoria_vai_para_a_proxima_pergunta(cfg, agora_fixo) -> None:
    provedor = ProvedorFalso("a", [[TextoParcial("Anotado.")], [TextoParcial("Azul.")]])
    assistente = _assistente(cfg, provedor, agora_fixo)
    await _resposta(assistente, "minha cor favorita é azul")
    await _resposta(assistente, "qual é minha cor favorita?")
    conteudos = [m["content"] for m in provedor.chamadas[1]]
    assert "minha cor favorita é azul" in conteudos


def test_memoria_curta_descarta_trocas_antigas() -> None:
    memoria = MemoriaCurta(max_trocas=2)
    for i in range(3):
        memoria.adicionar_troca([{"role": "user", "content": str(i)}])
    assert [m["content"] for m in memoria.mensagens()] == ["1", "2"]
    assert MemoriaCurta(0).mensagens() == []


def test_prompt_tem_personalidade_data_e_skills(cfg, agora_fixo) -> None:
    prompt = montar_prompt_sistema(cfg, REGISTRO.listar(), agora_fixo)
    assert "Você é Jarvis" in prompt and '"senhor"' in prompt
    assert "23 de novembro de 2026" in prompt and "14 horas e 35 minutos" in prompt
    assert "abrir_site" in prompt and "youtube" in prompt


def test_divisor_de_frases() -> None:
    divisor = DivisorFrases(min_caracteres=12)
    frases = []
    for pedaco in ["Pronto, senhor. O Spo", "tify está aberto. Toca", "ndo 3.5 horas de música"]:
        frases += divisor.alimentar(pedaco)
    frases += divisor.finalizar()
    assert frases == [
        "Pronto, senhor.",
        "O Spotify está aberto.",
        "Tocando 3.5 horas de música",
    ]


def test_divisor_corta_so_a_primeira_frase_na_virgula() -> None:
    divisor = DivisorFrases(min_caracteres=12, min_virgula_inicial=25)
    frases = []
    for pedaco in [
        "A luz do Sol contém todas as cores, mas a atmosfera ",
        "espalha mais o azul, que tem onda curta. Por isso, ",
        "o céu parece azul.",
    ]:
        frases += divisor.alimentar(pedaco)
    frases += divisor.finalizar()
    assert frases == [
        "A luz do Sol contém todas as cores,",
        "mas a atmosfera espalha mais o azul, que tem onda curta.",
        "Por isso, o céu parece azul.",
    ]


def test_divisor_nao_corta_virgula_cedo_demais() -> None:
    divisor = DivisorFrases(min_virgula_inicial=25)
    assert divisor.alimentar("Sim, senhor, ") == []
    assert DivisorFrases(min_virgula_inicial=None).alimentar("x" * 40 + ", resto") == []


def test_divisor_junta_frases_curtas() -> None:
    divisor = DivisorFrases(min_caracteres=12)
    assert divisor.alimentar("Ok. Sim. Agora é a frase longa. ") == [
        "Ok. Sim. Agora é a frase longa."
    ]


def test_config_real_carrega(tmp_path) -> None:
    from jarvis.config import CONFIG_PADRAO, Segredos

    cfg = carregar_config(CONFIG_PADRAO, segredos=Segredos(_env_file=None))
    assert cfg.llm.ordem == ["groq", "groq_qwen", "gemini", "ollama"]
    assert cfg.llm.provedores["ollama"].chave_env is None
    assert "segredos" not in cfg.model_dump()
    # Arquivo inexistente cai nos padrões.
    padrao = carregar_config(tmp_path / "nao_existe.yaml", segredos=Segredos(_env_file=None))
    assert padrao.assistente.nome == "Jarvis"


def test_chave_vazia_conta_como_ausente(monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis.config import Segredos

    monkeypatch.setenv("GROQ_API_KEY", "   ")
    assert Segredos(_env_file=None).chave("GROQ_API_KEY") is None
    monkeypatch.setenv("GROQ_API_KEY", "gsk_teste")
    assert Segredos(_env_file=None).chave("GROQ_API_KEY") == "gsk_teste"
