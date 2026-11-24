"""F10: cérebro mais resistente, comandos encadeados, novos atalhos e calibração da wake word."""

from __future__ import annotations

import pytest

from jarvis.audio.calibracao import atualizar_limiar_no_yaml, sugerir_limiar
from jarvis.brain.llm import LLMComFallback, LLMErroDefinitivo, LLMErroTransitorio, TextoParcial
from jarvis.config import Segredos
from jarvis.core.assistant import Assistente
from jarvis.core.intents import (
    IntentLocal,
    detectar_intent,
    detectar_sequencia,
    resposta_sequencia,
)
from jarvis.skills.base import SkillResult
from tests.conftest import ProvedorFalso, sem_espera

# ================= descanso dos provedores =================


class Relogio:
    def __init__(self) -> None:
        self.agora = 1000.0

    def __call__(self) -> float:
        return self.agora


def _ok(texto: str = "oi") -> list:
    return [TextoParcial(texto)]


async def _pedir(llm: LLMComFallback) -> str:
    return "".join([e.texto async for e in llm.stream([{"role": "user", "content": "x"}], [])])


async def test_provedor_que_falha_vai_para_o_fim_da_fila() -> None:
    relogio = Relogio()
    a = ProvedorFalso("a", [LLMErroTransitorio("503"), LLMErroTransitorio("503"), _ok("a")])
    b = ProvedorFalso("b", [_ok("b1"), _ok("b2")])
    llm = LLMComFallback([a, b], max_tentativas=2, dormir=sem_espera, relogio=relogio)

    assert await _pedir(llm) == "b1" and len(a.chamadas) == 2
    assert llm.descansando() == ["a"]
    assert await _pedir(llm) == "b2" and len(a.chamadas) == 2  # nem tentou o "a"

    relogio.agora += LLMComFallback.DESCANSO_S + 1
    assert await _pedir(llm) == "a" and llm.descansando() == []


async def test_limite_por_minuto_descansa_o_tempo_pedido() -> None:
    relogio = Relogio()
    a = ProvedorFalso("a", [LLMErroTransitorio("429", espera_s=30)])
    b = ProvedorFalso("b", [_ok()])
    llm = LLMComFallback([a, b], dormir=sem_espera, relogio=relogio)
    await _pedir(llm)
    assert len(a.chamadas) == 1  # 30 s é muito para esperar calado: foi direto para o b
    relogio.agora += 29
    assert llm.descansando() == ["a"]
    relogio.agora += 2
    assert llm.descansando() == []


async def test_erro_definitivo_descansa_muito_mais() -> None:
    relogio = Relogio()
    a = ProvedorFalso("a", [LLMErroDefinitivo("404")])
    llm = LLMComFallback([a, ProvedorFalso("b", [_ok()])], dormir=sem_espera, relogio=relogio)
    await _pedir(llm)
    relogio.agora += LLMComFallback.DESCANSO_S + 1
    assert llm.descansando() == ["a"]


async def test_se_todos_descansam_ainda_tenta() -> None:
    relogio = Relogio()
    a = ProvedorFalso("a", [LLMErroTransitorio("x"), _ok("voltou")])
    llm = LLMComFallback([a], max_tentativas=1, dormir=sem_espera, relogio=relogio)
    with pytest.raises(Exception):  # noqa: B017
        await _pedir(llm)
    assert await _pedir(llm) == "voltou"


def test_chave_do_openrouter_e_lida() -> None:
    segredos = Segredos(_env_file=None, openrouter_api_key="sk-or-teste")
    assert segredos.chave("OPENROUTER_API_KEY") == "sk-or-teste"


# ================= comandos encadeados =================


FAVORITOS = {"youtube": "https://www.youtube.com"}


@pytest.mark.parametrize(
    ("frase", "skills"),
    [
        ("minimiza tudo e abre a pasta downloads", ["mostrar_area_de_trabalho", "abrir_pasta"]),
        ("abre o youtube e aumenta o volume", ["abrir_site", "volume"]),
        (
            "pausa a música e depois mostra a área de trabalho",
            ["midia", "mostrar_area_de_trabalho"],
        ),
        ("abre o projeto jarvis e roda os testes", ["abrir_projeto", "rodar_tarefa"]),
        ("que horas são e como está o tempo", ["hora_atual", "clima"]),
    ],
)
def test_sequencias_de_atalhos(frase: str, skills: list[str]) -> None:
    assert [i.skill for i in detectar_sequencia(frase, FAVORITOS)] == skills


@pytest.mark.parametrize(
    "frase",
    [
        "abre o spotify e toca algo do queen",  # uma parte precisa do LLM
        "jogar pedra papel e tesoura",  # o "e" faz parte do nome do jogo
        "coloca o chrome e o vs code lado a lado",
        "abre o youtube",  # uma parte só
        "que horas são e depois abre o youtube e minimiza tudo e mostra a área de trabalho",
    ],
)
def test_frases_que_nao_viram_sequencia(frase: str) -> None:
    assert detectar_sequencia(frase, FAVORITOS) is None


def test_resposta_da_sequencia_numa_frase_so() -> None:
    intents = [IntentLocal("mostrar_area_de_trabalho"), IntentLocal("abrir_pasta", {"pasta": "x"})]
    ok = [
        SkillResult(True, "Área de trabalho à mostra"),
        SkillResult(True, "Pasta downloads aberta"),
    ]
    assert resposta_sequencia(intents, ok, "senhor") == (
        "Pronto, senhor. Área de trabalho à mostra. Pasta downloads aberta."
    )
    falhou = [ok[0], SkillResult(False, "Não conheço a pasta x")]
    texto = resposta_sequencia(intents, falhou, "senhor")
    assert (
        texto
        == "Pronto, senhor. Área de trabalho à mostra. Desculpe, senhor. Não conheço a pasta x."
    )


async def test_assistente_roda_a_sequencia_em_ordem_sem_llm(cfg, agora_fixo) -> None:
    provedor = ProvedorFalso("x", [])
    assistente = Assistente(cfg, LLMComFallback([provedor]), agora=lambda: agora_fixo)
    resposta = "".join([p async for p in assistente.responder("que horas são e que dia é hoje")])
    assert resposta.startswith("São 14:35") or "14" in resposta
    assert "novembro" in resposta and provedor.chamadas == []


# ================= novos atalhos =================


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("liga o não perturbe", IntentLocal("nao_perturbe", {"ativar": True})),
        ("Jarvis, modo não perturbe", IntentLocal("nao_perturbe", {"ativar": True})),
        ("desliga o não perturbe", IntentLocal("nao_perturbe", {"ativar": False})),
        ("sai do modo não perturbe", IntentLocal("nao_perturbe", {"ativar": False})),
        ("quais são os meus lembretes?", IntentLocal("listar_lembretes")),
        ("mostra meus lembretes", IntentLocal("listar_lembretes")),
    ],
)
def test_novos_atalhos(frase: str, esperado: IntentLocal) -> None:
    assert detectar_intent(frase, FAVORITOS) == esperado


# ================= calibração da wake word =================


def test_limiar_entre_o_ambiente_e_a_sua_voz() -> None:
    s = sugerir_limiar([0.9, 0.7, 0.85, 0.3, 0.8], 0.1)
    assert s.confiavel and s.limiar == 0.34  # ignora a pior tentativa (0.3)
    assert "4 de 5" in s.explicacao


def test_voz_parecida_com_o_ambiente_nao_e_confiavel() -> None:
    s = sugerir_limiar([0.2, 0.15], 0.18)
    assert not s.confiavel and s.limiar == 0.23


def test_limiar_fica_dentro_dos_limites() -> None:
    assert sugerir_limiar([0.99, 0.99, 0.99], 0.0).limiar <= 0.85
    assert sugerir_limiar([0.2, 0.2], 0.0).limiar >= 0.15
    assert not sugerir_limiar([], 0.1).confiavel


def test_salva_so_o_limiar_da_wake_word() -> None:
    texto = (
        "vad:\n  # limiar do VAD\n  limiar: 0.5\n\n"
        "wake_word:\n  ativo: true\n  # nota mínima\n  limiar: 0.5\n\n"
        "barge_in:\n  limiar_vad: 0.7\n"
    )
    novo = atualizar_limiar_no_yaml(texto, 0.37)
    assert novo == texto.replace(
        "  # nota mínima\n  limiar: 0.5", "  # nota mínima\n  limiar: 0.37"
    )
    with pytest.raises(ValueError):
        atualizar_limiar_no_yaml("vad:\n  limiar: 0.5\n", 0.3)
