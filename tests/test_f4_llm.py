"""F4: correções do teste ao vivo (roteador de ferramentas, Gemini, Retry-After)."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from jarvis.brain import roteador
from jarvis.brain.llm import (
    ChamadasFerramenta,
    LLMComFallback,
    LLMErroTransitorio,
    TextoParcial,
    ToolCall,
)
from jarvis.brain.openai_compat import AcumuladorToolCalls
from jarvis.core.assistant import Assistente
from jarvis.skills.registry import REGISTRO
from tests.conftest import ProvedorFalso


def _nomes(texto: str, anteriores=()) -> set[str]:
    skills, _ = roteador.selecionar(texto, REGISTRO.listar(), anteriores)
    return {s.nome for s in skills}


@pytest.mark.parametrize(
    ("texto", "deve_ter", "nao_deve_ter"),
    [
        ("me lembra de ligar pra mãe daqui a 10 minutos", {"criar_lembrete"}, {"desligar"}),
        ("vai chover em Florianópolis?", {"clima"}, {"criar_lembrete", "desligar"}),
        ("abre o photoshop", {"abrir_app", "abrir_site"}, {"desligar"}),
        ("desliga o computador", {"desligar"}, {"clima"}),
        ("lembre que meu time é o Criciúma", {"lembrar_fato"}, {"desligar"}),
        ("bota um som aí", {"midia", "volume"}, {"desligar"}),
        ("o que tem na minha tela?", {"descrever_tela"}, {"desligar"}),
    ],
)
def test_roteador_escolhe_categorias(
    texto: str, deve_ter: set[str], nao_deve_ter: set[str]
) -> None:
    nomes = _nomes(texto)
    assert deve_ter <= nomes
    assert not (nao_deve_ter & nomes)


def test_roteador_sem_pistas_usa_o_padrao_e_lembra_o_assunto_anterior() -> None:
    assert {"abrir_app", "abrir_site"} <= _nomes("me conta uma piada")
    _, detectadas = roteador.selecionar("como está o tempo?", REGISTRO.listar())
    assert "clima" in _nomes("e amanhã?", detectadas)


def test_roteador_corta_bastante_o_tamanho() -> None:
    todas = len(json.dumps(REGISTRO.ferramentas_openai()))
    skills, _ = roteador.selecionar("vai chover amanhã?", REGISTRO.listar())
    parte = len(json.dumps([s.para_openai() for s in skills]))
    assert parte < todas / 4


def test_acumulador_guarda_campos_extras_do_gemini() -> None:
    acc = AcumuladorToolCalls()
    delta = NS(
        index=None,
        id="c1",
        function=NS(name="hora_atual", arguments="{}"),
        model_extra={"extra_content": {"google": {"thought_signature": "abc"}}},
    )
    acc.adicionar([delta])
    (chamada,) = acc.finalizar()
    assert chamada.extra == {"extra_content": {"google": {"thought_signature": "abc"}}}


async def test_assistente_devolve_a_assinatura_na_rodada_seguinte(cfg) -> None:
    extra = {"extra_content": {"google": {"thought_signature": "abc"}}}
    provedor = ProvedorFalso(
        "gemini",
        [
            [ChamadasFerramenta([ToolCall("c1", "hora_atual", "{}", extra)])],
            [TextoParcial("São duas da tarde, senhor.")],
        ],
    )
    assistente = Assistente(cfg, LLMComFallback([provedor]))
    cfg.intents_locais.ativo = False
    _ = [p async for p in assistente.responder("que horas são?")]
    tool_call = provedor.chamadas[1][-2]["tool_calls"][0]
    assert tool_call["extra_content"] == extra["extra_content"]


async def test_texto_antes_da_ferramenta_e_descartado(cfg) -> None:
    # Regressão do teste ao vivo: o gpt-oss escrevia lixo antes de chamar a tool.
    provedor = ProvedorFalso(
        "groq",
        [
            [
                TextoParcial("Timer … …\n…\nOops"),
                ChamadasFerramenta([ToolCall("c1", "hora_atual", "{}")]),
            ],
            [TextoParcial("São duas da tarde, senhor.")],
        ],
    )
    cfg.intents_locais.ativo = False
    assistente = Assistente(cfg, LLMComFallback([provedor]))
    resposta = "".join([p async for p in assistente.responder("que horas são?")])
    assert resposta == "São duas da tarde, senhor."
    assert provedor.chamadas[1][-2]["content"] == ""  # o lixo nem volta para o LLM


@pytest.mark.parametrize(
    ("bruto", "limpo"),
    [
        ("Pronto, senhor.\n…\n...\n  …  ", "Pronto, senhor."),
        ("Espere… … … pronto.", "Espere… pronto."),
        ("Uma frase.\nOutra frase.", "Uma frase. Outra frase."),
        ("…\n...", ""),
        # Mensagens grudadas (comentário + final do gpt-oss): fica a última.
        (
            "O volume está em 40%, senhor.O volume está em 40%, senhor.",
            "O volume está em 40%, senhor.",
        ),
        ("Entendido, senhor.Pronto, senhor. Anotado.", "Pronto, senhor. Anotado."),
        ("Pronto, senhor. Lembrete lembr…Pronto, senhor. Esqueci.", "Pronto, senhor. Esqueci."),
        # Números e frases normais não são cortados.
        ("São 3.5 graus. Amanhã esfria.", "São 3.5 graus. Amanhã esfria."),
    ],
)
def test_limpar_texto_llm(bruto: str, limpo: str) -> None:
    from jarvis.core.assistant import limpar_texto_llm

    assert limpar_texto_llm(bruto) == limpo


def test_prompt_so_leva_orientacoes_das_ferramentas_oferecidas(cfg) -> None:
    from datetime import datetime

    from jarvis.brain.prompt import montar_prompt_sistema

    clima = [REGISTRO.obter("clima")]
    prompt_clima = montar_prompt_sistema(cfg, clima, datetime(2026, 11, 23, 14, 0))
    assert "cidade padrão" in prompt_clima
    assert "criar_lembrete" not in prompt_clima and "confirmação" not in prompt_clima
    sistema = [REGISTRO.obter("desligar")]
    assert "já pedem confirmação" in montar_prompt_sistema(cfg, sistema, datetime(2026, 11, 23))
    assert len(prompt_clima) < 3200


def test_preparar_para_gemini_assina_chamadas_de_outro_modelo() -> None:
    from jarvis.brain.openai_compat import ASSINATURA_EXTERNA, preparar_para_gemini

    propria = {"id": "a", "extra_content": {"google": {"thought_signature": "real"}}}
    de_outro = {"id": "b"}
    mensagens = [
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": "", "tool_calls": [propria, de_outro]},
    ]
    preparadas = preparar_para_gemini(mensagens)
    chamadas = preparadas[1]["tool_calls"]
    assert chamadas[0]["extra_content"]["google"]["thought_signature"] == "real"
    assert chamadas[1]["extra_content"]["google"]["thought_signature"] == ASSINATURA_EXTERNA
    assert "extra_content" not in de_outro  # não altera a mensagem original


async def test_retry_after_longo_troca_de_provedor_sem_esperar() -> None:
    esperas: list[float] = []

    async def dormir(s: float) -> None:
        esperas.append(s)

    groq = ProvedorFalso("groq", [LLMErroTransitorio("429", espera_s=20.0)])
    gemini = ProvedorFalso("gemini", [[TextoParcial("ok")]])
    llm = LLMComFallback([groq, gemini], max_tentativas=3, dormir=dormir)
    assert [e async for e in llm.stream([], [])] == [TextoParcial("ok")]
    assert esperas == [] and len(groq.chamadas) == 1


async def test_retry_after_curto_e_respeitado() -> None:
    esperas: list[float] = []

    async def dormir(s: float) -> None:
        esperas.append(s)

    groq = ProvedorFalso("groq", [LLMErroTransitorio("429", espera_s=2.5), [TextoParcial("ok")]])
    llm = LLMComFallback([groq], max_tentativas=2, espera_base_s=1.0, dormir=dormir)
    assert [e async for e in llm.stream([], [])] == [TextoParcial("ok")]
    assert esperas == [2.5]
