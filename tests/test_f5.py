"""F5: mini-jogos por voz (lógica pura + sessão + integração com o assistente)."""

from __future__ import annotations

import itertools
import random

import pytest

from jarvis.brain.llm import ChamadasFerramenta, LLMComFallback, ToolCall
from jarvis.core.assistant import Assistente
from jarvis.core.intents import IntentLocal, detectar_intent
from jarvis.jogos.adivinhacao import Contradicao, Dica, JarvisPensa, UsuarioPensa
from jarvis.jogos.forca import ERROS_MAXIMOS, PALAVRAS, Forca, interpretar_letra
from jarvis.jogos.ppt import PedraPapelTesoura, interpretar_jogada, resultado
from jarvis.jogos.quiz import BANCO, Quiz, interpretar_resposta
from jarvis.jogos.sessao import GerenciadorJogos, interpretar_dica
from jarvis.jogos.texto import extrair_numero, quer_sair
from jarvis.jogos.velha import JogoDaVelha, interpretar_posicao, melhor_jogada, vencedor
from tests.conftest import ProvedorFalso, sem_espera

# ================= texto =================


@pytest.mark.parametrize(
    ("fala", "numero"),
    [
        ("42", 42),
        ("é o 7", 7),
        ("quarenta e dois", 42),
        ("cinquenta", 50),
        ("treze", 13),
        ("cem", 100),
        ("acho que é vinte e um", 21),
        ("nenhum número aqui", None),
    ],
)
def test_extrair_numero(fala: str, numero: int | None) -> None:
    assert extrair_numero(fala) == numero


@pytest.mark.parametrize(
    "fala", ["sair do jogo", "Jarvis, parar de jogar", "desisto", "chega de jogo"]
)
def test_quer_sair(fala: str) -> None:
    assert quer_sair(fala)
    assert not quer_sair("sete")


# ================= adivinhação =================


def test_jarvis_pensa() -> None:
    jogo = JarvisPensa(1, 100, random.Random(1))
    alvo = jogo.segredo
    assert jogo.chutar(1 if alvo > 1 else 2) in (Dica.MAIOR, Dica.MENOR)
    assert jogo.chutar(alvo) is Dica.ACERTOU
    assert jogo.terminou and jogo.tentativas == 2
    with pytest.raises(ValueError):
        JarvisPensa(1, 100, random.Random(1)).chutar(500)


@pytest.mark.parametrize("segredo", [1, 37, 50, 64, 100])
def test_usuario_pensa_acha_em_ate_7_palpites(segredo: int) -> None:
    jogo = UsuarioPensa(1, 100)
    palpite = jogo.palpite
    while True:
        if palpite == segredo:
            assert jogo.responder(Dica.ACERTOU) is None
            break
        palpite = jogo.responder(Dica.MAIOR if segredo > palpite else Dica.MENOR)
    assert jogo.tentativas <= 7


def test_usuario_pensa_percebe_contradicao() -> None:
    jogo = UsuarioPensa(1, 3)  # palpite 2
    jogo.responder(Dica.MAIOR)  # então é 3
    with pytest.raises(Contradicao):
        jogo.responder(Dica.MAIOR)  # "maior que 3"? impossível


@pytest.mark.parametrize(
    ("fala", "dica"),
    [
        ("maior", Dica.MAIOR),
        ("é mais", Dica.MAIOR),
        ("menor", Dica.MENOR),
        ("não, é menos", Dica.MENOR),
        ("acertou!", Dica.ACERTOU),
        ("isso", Dica.ACERTOU),
        ("é esse mesmo", Dica.ACERTOU),
        ("sei lá", None),
    ],
)
def test_interpretar_dica(fala: str, dica: Dica | None) -> None:
    assert interpretar_dica(fala) == dica


# ================= jogo da velha =================


def test_vencedor() -> None:
    assert vencedor(tuple("XXX      ")) == "X"
    assert vencedor(tuple("O  O  O  ")) == "O"
    assert vencedor(tuple("XOXXOOOXX")) == "empate"
    assert vencedor(tuple("X        ")) is None


def test_minimax_bloqueia_e_ganha() -> None:
    assert melhor_jogada(tuple("XX  O    ")) == 2  # bloqueia a linha de cima
    assert melhor_jogada(tuple("OO XX    ")) == 2  # prefere ganhar a bloquear


def test_jarvis_dificil_nunca_perde() -> None:
    """Todas as sequências de jogadas do usuário contra o nível difícil."""

    def explorar(jogo: JogoDaVelha) -> None:
        for posicao in jogo.livres():
            copia = JogoDaVelha("dificil", random.Random(0), list(jogo.casas))
            copia.jogar_usuario(posicao)
            if copia.resultado is None:
                copia.jogar_jarvis()
            assert copia.resultado != "X"
            if copia.resultado is None:
                explorar(copia)

    explorar(JogoDaVelha("dificil", random.Random(0)))


@pytest.mark.parametrize(
    ("fala", "posicao"),
    [
        ("canto superior esquerdo", 1),
        ("no canto de baixo da direita", 9),
        ("o centro", 5),
        ("meio de cima", 2),
        ("meio da esquerda", 4),
        ("sete", 7),
        ("posição 3", 3),
        ("dez", None),
    ],
)
def test_interpretar_posicao(fala: str, posicao: int | None) -> None:
    from jarvis.jogos.texto import normalizar

    assert interpretar_posicao(normalizar(fala)) == posicao


def test_casa_ocupada() -> None:
    jogo = JogoDaVelha("dificil", random.Random(0))
    jogo.jogar_usuario(5)
    with pytest.raises(ValueError, match="ocupada"):
        jogo.jogar_usuario(5)


# ================= forca =================


@pytest.mark.parametrize(
    ("fala", "letra"),
    [
        ("a", "a"),
        ("letra a", "a"),
        ("Letra Bê.", "b"),
        ("agá", "h"),
        ("jota", "j"),
        ("é o z", "z"),
        ("cedilha", "c"),
        ("abacaxi", None),
        ("letra b e c", "b"),
    ],
)
def test_interpretar_letra(fala: str, letra: str | None) -> None:
    assert interpretar_letra(fala) == letra


def test_forca_ignora_acentos_e_conta_erros() -> None:
    jogo = Forca("maçã")
    assert jogo.chutar_letra("a") is True  # revela "a" e "ã"
    assert jogo.falavel() == "branco, a, branco, ã"
    assert jogo.chutar_letra("c") is True  # revela "ç"
    assert jogo.chutar_letra("a") is None  # repetida
    assert jogo.chutar_letra("m") is True
    assert jogo.ganhou and jogo.mascara() == "m a ç ã"


def test_forca_perde_e_chute_de_palavra() -> None:
    jogo = Forca("girafa")
    for letra in "zxwvuk":
        jogo.chutar_letra(letra)
    assert jogo.perdeu and jogo.erros == ERROS_MAXIMOS
    outro = Forca("pão de queijo")
    assert outro.chutar_palavra("pao de queijo")
    assert outro.ganhou


def test_palavras_da_forca_sao_falaveis() -> None:
    for palavra in PALAVRAS:
        assert all(c.isalpha() or c == " " for c in palavra), palavra


# ================= quiz =================


def test_banco_do_quiz_bem_formado() -> None:
    assert len(BANCO) >= 25
    assert len({p.enunciado for p in BANCO}) == len(BANCO)
    for p in BANCO:
        assert len(p.alternativas) == 3 and 0 <= p.correta <= 2
        assert len(set(p.alternativas)) == 3


@pytest.mark.parametrize(
    ("fala", "indice"),
    [
        ("letra B", 1),
        ("bê", 1),
        ("Canberra", 1),
        ("acho que é Sydney", 0),
        ("c", 2),
        ("sei lá", None),
    ],
)
def test_interpretar_resposta_do_quiz(fala: str, indice: int | None) -> None:
    pergunta = next(p for p in BANCO if "Austrália" in p.enunciado)
    assert interpretar_resposta(fala, pergunta) == indice


def test_quiz_conta_acertos() -> None:
    quiz = Quiz(3, random.Random(5))
    acertou, _ = quiz.responder(quiz.atual.correta)
    assert acertou
    quiz.responder((quiz.atual.correta + 1) % 3)
    quiz.responder(quiz.atual.correta)
    assert quiz.terminou and quiz.acertos == 2


# ================= pedra, papel e tesoura =================


def test_regras_ppt() -> None:
    assert resultado("pedra", "tesoura") == "voce"
    assert resultado("pedra", "papel") == "jarvis"
    assert resultado("papel", "papel") == "empate"
    assert interpretar_jogada("Tesoura!") == "tesoura"
    assert interpretar_jogada("pedra ou papel") is None


def test_melhor_de_tres_termina_com_dois_pontos() -> None:
    jogo = PedraPapelTesoura(3, random.Random(3))
    for _ in itertools.count():
        if jogo.terminou:
            break
        jogo.jogar("pedra")
    assert max(jogo.pontos_voce, jogo.pontos_jarvis) == 2
    with pytest.raises(ValueError):
        PedraPapelTesoura(4)


# ================= sessão =================


def test_sessao_adivinhacao_ate_acertar() -> None:
    g = GerenciadorJogos(random.Random(7))
    g.iniciar("adivinhacao")
    segredo = g.ativo.logica.segredo
    assert "Diga um número" in g.jogar("banana").texto
    final = g.jogar(str(segredo))
    assert final.terminou and "Acertou" in final.texto
    assert g.ativo is None


def test_sessao_sair_do_jogo_mostra_placar() -> None:
    g = GerenciadorJogos(random.Random(7))
    g.iniciar("pedra_papel_tesoura", melhor_de=5)
    g.jogar("pedra")
    saida = g.jogar("sair do jogo")
    assert saida.terminou and "Placar" in saida.texto and g.ativo is None


def test_sessao_velha_mostra_jogada_e_desenho() -> None:
    g = GerenciadorJogos(random.Random(0))
    g.iniciar("velha", dificuldade="dificil")
    resposta = g.jogar("centro")
    assert "Joguei no" in resposta.texto
    assert "X" in g.desenho()
    assert "já está ocupada" in g.jogar("cinco").texto


def test_sessao_forca_chute_de_palavra() -> None:
    g = GerenciadorJogos(random.Random(0))
    g.iniciar("forca")
    palavra = g.ativo.logica.palavra
    assert g.jogar(f"letra {palavra[0]}").texto.startswith("Tem ")
    final = g.jogar(f"a palavra é {palavra}")
    assert final.terminou and palavra in final.texto


def test_sessao_adivinhacao_inversa() -> None:
    g = GerenciadorJogos()
    assert "É 50?" in g.iniciar("adivinhacao_inversa")
    assert g.jogar("maior").texto == "É 75?"
    assert g.jogar("acertou").terminou


# ================= integração com o assistente =================


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("vamos jogar forca", IntentLocal("iniciar_jogo", {"jogo": "forca"})),
        ("Jarvis, quero jogar jogo da velha", IntentLocal("iniciar_jogo", {"jogo": "velha"})),
        ("joga adivinhação comigo", IntentLocal("iniciar_jogo", {"jogo": "adivinhacao"})),
        (
            "jogar pedra papel e tesoura melhor de 5",
            IntentLocal("iniciar_jogo", {"jogo": "pedra_papel_tesoura", "melhor_de": 5}),
        ),
        ("bora jogar quiz", IntentLocal("iniciar_jogo", {"jogo": "quiz"})),
        ("vamos jogar xadrez", None),
    ],
)
def test_atalho_local_de_jogos(frase: str, esperado: IntentLocal | None) -> None:
    assert detectar_intent(frase, {}) == esperado


async def _resposta(assistente: Assistente, texto: str) -> str:
    return "".join([p async for p in assistente.responder(texto)])


async def test_partida_inteira_sem_llm(cfg) -> None:
    provedor = ProvedorFalso("a", [])
    assistente = Assistente(cfg, LLMComFallback([provedor], dormir=sem_espera))
    assistente.jogos.rng = random.Random(3)
    abertura = await _resposta(assistente, "vamos jogar pedra papel e tesoura")
    assert "melhor de 3" in abertura
    for _ in range(10):
        if assistente.jogos.ativo is None:
            break
        await _resposta(assistente, "papel")
    assert assistente.jogos.ativo is None
    assert provedor.chamadas == []  # nenhuma jogada passou pelo LLM
    assert await _resposta(assistente, "repete") == assistente.ultima_resposta


async def test_jogo_iniciado_pelo_llm_fala_a_abertura_literal(cfg) -> None:
    provedor = ProvedorFalso(
        "a", [[ChamadasFerramenta([ToolCall("c1", "iniciar_jogo", '{"jogo": "forca"}')])]]
    )
    assistente = Assistente(cfg, LLMComFallback([provedor], dormir=sem_espera))
    resposta = await _resposta(assistente, "bora um joguinho de adivinhar palavras com letras")
    assert resposta.startswith("Forca!")
    assert len(provedor.chamadas) == 1  # não gastou uma segunda chamada para parafrasear
    assert assistente.jogos.ativo is not None


async def test_jogo_no_modo_voz_continua_ouvindo(cfg, monkeypatch) -> None:
    from jarvis.core.voice_loop import Componentes, Pedido, SessaoVoz
    from tests.test_f3 import (
        _MicrofoneFalso,
        _ReprodutorFalso,
        _STTFalso,
        _TTSFalso,
        _VADFixo,
    )

    comp = Componentes(
        microfone=_MicrofoneFalso(),
        reprodutor=_ReprodutorFalso(),
        vad_gravacao=_VADFixo(),
        vad_barge_in=_VADFixo(),
        stt=_STTFalso(["vamos jogar adivinhação", "", ""]),
        tts=_TTSFalso(),
        wake=None,
        llm=LLMComFallback([ProvedorFalso("a", [])], dormir=sem_espera),
    )
    s = SessaoVoz(cfg, comp)
    await s.atender(Pedido("wake"))
    assert s.assistente.jogos.ativo is not None
    pedido = s._pedidos.get_nowait()
    assert pedido.origem == "jogo"  # já volta a ouvir, sem wake word
    s._pedido_pendente = False
    await s.atender(pedido)  # silêncio 1: tenta de novo
    pedido = s._pedidos.get_nowait()
    s._pedido_pendente = False
    await s.atender(pedido)  # silêncio 2: para de ouvir sozinho
    assert s._pedidos.empty()
    assert s.assistente.jogos.ativo is not None  # o jogo continua para depois
    # Fora do jogo o Whisper usa o prompt padrão; durante o jogo, o vocabulário dele.
    assert comp.stt.vocabularios[0] is None
    assert "Sete" in comp.stt.vocabularios[1]


def test_pedra_mal_reconhecida_ainda_vale() -> None:
    assert interpretar_jogada("Pedro.") == "pedra"
    assert interpretar_jogada("Tesouro") == "tesoura"
    assert interpretar_jogada("Ezule.") is None
