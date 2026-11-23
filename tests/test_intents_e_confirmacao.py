from __future__ import annotations

import pytest

from jarvis.core.intents import IntentLocal, detectar_intent, resposta_local
from jarvis.safety.confirm import eh_confirmacao
from jarvis.skills.base import SkillResult

FAV = {"youtube": "https://www.youtube.com", "github": "https://github.com"}


@pytest.mark.parametrize(
    "frase",
    [
        "Que horas são?",
        "Jarvis, que horas são",
        "que hora é",
        "me diz as horas",
        "Qual é a hora agora?",
    ],
)
def test_hora(frase: str) -> None:
    assert detectar_intent(frase, FAV) == IntentLocal("hora_atual")


@pytest.mark.parametrize("frase", ["Que dia é hoje?", "qual a data de hoje", "Hoje é que dia?"])
def test_data(frase: str) -> None:
    assert detectar_intent(frase, FAV) == IntentLocal("data_atual")


@pytest.mark.parametrize("frase", ["Abre o YouTube", "Jarvis, abrir o github.", "vai no youtube"])
def test_abrir_favorito(frase: str) -> None:
    intent = detectar_intent(frase, FAV)
    assert intent is not None and intent.skill == "abrir_site"


@pytest.mark.parametrize(
    "frase",
    [
        "que horas são em Tóquio",
        "abre o site da minha faculdade",
        "me conta uma piada",
        "abre o youtube e pesquisa lofi",
    ],
)
def test_frases_complexas_vao_para_o_llm(frase: str) -> None:
    assert detectar_intent(frase, FAV) is None


def test_resposta_local() -> None:
    hora = resposta_local(IntentLocal("hora_atual"), SkillResult(True, "São 14 horas"), "senhor")
    assert hora == "São 14 horas, senhor."
    site = resposta_local(
        IntentLocal("abrir_site"), SkillResult(True, "youtube aberto no navegador"), "senhor"
    )
    assert site == "Pronto, senhor. Youtube aberto no navegador."
    erro = resposta_local(IntentLocal("hora_atual"), SkillResult(False, "Falhou"), "senhor")
    assert erro.startswith("Desculpe, senhor.")


@pytest.mark.parametrize("resposta", ["sim", "Sim!", "confirmo", "pode sim", "Jarvis, sim"])
def test_confirmacoes_aceitas(resposta: str) -> None:
    assert eh_confirmacao(resposta)


@pytest.mark.parametrize(
    "resposta", ["não", "", None, "talvez", "sim não", "simulação", "acho que sim"]
)
def test_qualquer_outra_coisa_cancela(resposta: str | None) -> None:
    assert not eh_confirmacao(resposta)
