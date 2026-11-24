"""F6: agente do Dino com imagens sintéticas, freios, allowlist e integração.

Nenhum teste aperta teclas de verdade nem captura a tela.
"""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from jarvis.agentes import allowlist
from jarvis.agentes.base_agent import AgenteDeJogo, Freios, Teclado
from jarvis.agentes.controlador import ControladorAgente, frase_de_fim
from jarvis.agentes.dino import (
    Calibracao,
    EstadoDino,
    Leitura,
    calibrar,
    decidir,
    distancia_de_decolagem,
    estimar_pontos,
    ler_obstaculos,
    mascara_objetos,
    velocidade,
)
from jarvis.brain.llm import LLMComFallback
from jarvis.core.assistant import Assistente
from jarvis.core.intents import IntentLocal, detectar_intent
from jarvis.skills.base import SkillContext
from jarvis.skills.registry import REGISTRO
from tests.conftest import ProvedorFalso, sem_espera

CHAO = 160
INICIO = 20


def _cena(fundo: int = 33, cor: int = 172) -> np.ndarray:
    """Jogo sintético: linha do chão de 620 px (escala 1,0) e o dinossauro no começo."""
    img = np.full((200, 700), fundo, dtype=np.uint8)
    img[CHAO, INICIO : INICIO + 620] = cor
    img[CHAO - 47 : CHAO, INICIO : INICIO + 44] = cor  # dinossauro
    return img


def _obstaculo(img: np.ndarray, x: int, topo: int, base: int, cor: int = 172) -> None:
    """Retângulo de `base` até `topo` px acima do chão, começando em x."""
    img[CHAO - topo : CHAO - base, x : x + 20] = cor


@pytest.mark.parametrize(("fundo", "cor"), [(33, 172), (247, 83)], ids=["escuro", "claro"])
def test_calibracao(fundo: int, cor: int) -> None:
    cal = calibrar(_cena(fundo, cor))
    assert cal is not None
    assert cal.y_chao == CHAO
    assert cal.x_inicio == INICIO
    assert abs(cal.x_frente_dino - (INICIO + 43)) <= 1
    assert cal.escala == pytest.approx(1.0, abs=0.02)


def test_sem_jogo_na_tela_nao_calibra() -> None:
    assert calibrar(np.full((200, 700), 33, dtype=np.uint8)) is None


def _ler(img: np.ndarray, alcance: int = 300) -> Leitura:
    cal = calibrar(_cena())
    x0, y0, x1, y1 = cal.regiao()
    return ler_obstaculos(mascara_objetos(img[y0:y1, x0:x1]), cal, alcance)


def test_cacto_aparece_na_faixa_baixa() -> None:
    img = _cena()
    _obstaculo(img, INICIO + 44 + 3 + 80, topo=40, base=0)
    leitura = _ler(img)
    assert leitura.baixo is not None and abs(leitura.baixo - 80) <= 2


def test_passaro_medio_so_na_faixa_media() -> None:
    img = _cena()
    _obstaculo(img, INICIO + 150, topo=45, base=26)
    leitura = _ler(img)
    assert leitura.baixo is None and leitura.medio is not None


def test_passaro_alto_e_ignorado() -> None:
    img = _cena()
    _obstaculo(img, INICIO + 150, topo=90, base=55)
    assert _ler(img) == Leitura(None, None)


def test_obstaculo_fora_do_alcance_e_ignorado() -> None:
    img = _cena()
    _obstaculo(img, INICIO + 400, topo=40, base=0)
    assert _ler(img, alcance=100) == Leitura(None, None)


def test_modo_noite_invertido() -> None:
    # No modo noite o jogo inverte as cores: fundo claro e objetos escuros.
    img = _cena(fundo=247, cor=83)
    _obstaculo(img, INICIO + 120, topo=35, base=0, cor=83)
    cal = calibrar(img)
    x0, y0, x1, y1 = cal.regiao()
    assert ler_obstaculos(mascara_objetos(img[y0:y1, x0:x1]), cal, 300).baixo is not None


def test_nuvens_claras_nao_contam_como_obstaculo() -> None:
    img = _cena()
    img[CHAO - 30 : CHAO - 20, INICIO + 150 : INICIO + 200] = 60  # pouco diferente do fundo
    assert _ler(img) == Leitura(None, None)


# ---------- decisão ----------


def test_pula_quando_o_cacto_chega_no_alcance() -> None:
    estado = EstadoDino()
    assert decidir(Leitura(150, None), estado, 1.0, alcance_pulo=100) == []
    assert decidir(Leitura(90, None), estado, 1.0, alcance_pulo=100) == ["pular"]


def test_nao_pula_de_novo_no_ar_e_solta_a_tecla_no_tempo() -> None:
    estado = EstadoDino(pulando_ate=1.2, no_ar_ate=1.5)
    assert decidir(Leitura(50, None), estado, 1.1, 100) == []
    assert decidir(Leitura(50, None), estado, 1.25, 100) == ["soltar_pulo"]


def test_abaixa_para_passaro_medio_e_levanta_depois() -> None:
    estado = EstadoDino()
    assert decidir(Leitura(None, 80), estado, 1.0, 100) == ["abaixar"]
    estado.abaixado = True
    assert decidir(Leitura(None, 60), estado, 1.1, 100) == []
    assert decidir(Leitura(None, None), estado, 1.5, 100) == ["levantar"]


def test_abaixado_e_vem_cacto_levanta_e_pula() -> None:
    estado = EstadoDino(abaixado=True)
    assert decidir(Leitura(40, None), estado, 2.0, 100) == ["levantar", "pular"]


def test_fisica_do_jogo() -> None:
    assert velocidade(0) == 6.0
    assert velocidade(1000) == 13.0
    assert distancia_de_decolagem(6.0, 1.0) == 56
    assert distancia_de_decolagem(13.0, 1.5) == round((18.5 * 13 - 55) * 1.5)
    assert distancia_de_decolagem(1.0, 1.0) == 30  # mínimo
    assert estimar_pontos(0) == 0
    assert 400 < estimar_pontos(45) < 600


# ---------- freios e laço do agente ----------


class _TecladoFalso(Teclado):
    def __init__(self) -> None:
        self.eventos: list[tuple[str, int]] = []
        super().__init__(
            baixo=lambda vk: self.eventos.append(("baixo", vk)),
            cima=lambda vk: self.eventos.append(("cima", vk)),
        )


class _AgenteFalso(AgenteDeJogo):
    nome = "falso"

    def __init__(self, *args, fim_no_quadro: int | None = None, **kwargs) -> None:
        super().__init__(*args, fps=200, **kwargs)
        self.fim_no_quadro = fim_no_quadro
        self.quadros = 0

    def preparar(self) -> None: ...

    def capturar(self) -> np.ndarray:
        return np.zeros((2, 2), dtype=np.uint8)

    def passo(self, quadro: np.ndarray, agora: float) -> str | None:
        self.quadros += 1
        self.teclado.apertar(0x26)  # segura a seta: tem que ser solta na parada
        if self.fim_no_quadro is not None and self.quadros >= self.fim_no_quadro:
            return "fim de jogo"
        return None


def _freios(teclas: set[int] | None = None, cursor=(500, 500)) -> Freios:
    teclas = teclas if teclas is not None else set()
    return Freios(tecla_pressionada=lambda vk: vk in teclas, cursor=lambda: cursor)


def test_freios() -> None:
    assert _freios().motivo() is None
    assert _freios({0x7B}).motivo() == "tecla de pânico"
    assert _freios(cursor=(0, 2)).motivo() == "mouse no canto (failsafe)"


def test_tecla_de_panico_para_e_solta_tudo() -> None:
    teclas: set[int] = set()
    teclado = _TecladoFalso()
    agente = _AgenteFalso(teclado=teclado, freios=_freios(teclas))
    threading.Timer(0.1, lambda: teclas.add(0x7B)).start()
    resultado = agente.executar(duracao_max_s=5)
    assert resultado.motivo == "tecla de pânico"
    assert resultado.segundos < 1
    assert teclado.apertadas == set()
    assert teclado.eventos[-1] == ("cima", 0x26)


def test_vigia_para_mesmo_com_o_laco_travado() -> None:
    teclas: set[int] = set()
    teclado = _TecladoFalso()

    class _Travado(_AgenteFalso):
        def passo(self, quadro, agora):
            self.teclado.apertar(0x26)
            time.sleep(1.0)  # simula uma captura muito lenta
            return None

    agente = _Travado(teclado=teclado, freios=_freios(teclas))
    t = threading.Thread(target=agente.executar, kwargs={"duracao_max_s": 5})
    t.start()
    time.sleep(0.2)
    teclas.add(0x7B)
    time.sleep(0.1)
    # O laço ainda está dormindo, mas o vigia já parou e soltou as teclas.
    assert not agente.rodando
    assert teclado.apertadas == set()
    t.join()


def test_parar_por_fora_e_fim_de_jogo() -> None:
    agente = _AgenteFalso(teclado=_TecladoFalso(), freios=_freios())
    threading.Timer(0.1, agente.parar).start()
    assert agente.executar(duracao_max_s=5).motivo == "pedido de parada"
    outro = _AgenteFalso(teclado=_TecladoFalso(), freios=_freios(), fim_no_quadro=3)
    assert outro.executar(duracao_max_s=5).motivo == "fim de jogo"


# ---------- allowlist, controlador e skills ----------


def test_allowlist() -> None:
    assert allowlist.verificar("dino").endereco == "chrome://dino"
    for jogo in ("fortnite", "valorant", "lol", "minecraft", ""):
        with pytest.raises(allowlist.JogoNaoPermitido):
            allowlist.verificar(jogo)


def _controlador(fim_no_quadro: int = 3) -> ControladorAgente:
    return ControladorAgente(
        fabrica=lambda jogo, debug: _AgenteFalso(
            teclado=_TecladoFalso(), freios=_freios(), fim_no_quadro=fim_no_quadro
        )
    )


def test_controlador_recusa_jogo_fora_da_lista() -> None:
    with pytest.raises(allowlist.JogoNaoPermitido):
        _controlador().iniciar("fortnite")


def test_controlador_avisa_o_fim() -> None:
    controlador = _controlador()
    terminou = threading.Event()
    avisos: list[str] = []

    def ao_terminar(jogo, resultado, erro) -> None:
        avisos.append(frase_de_fim(jogo, resultado, erro, "senhor"))
        terminou.set()

    controlador.ao_terminar = ao_terminar
    controlador.iniciar("dino")
    assert terminou.wait(5)
    assert avisos[0].startswith("Perdi no Dino do Chrome")


async def test_skill_pede_confirmacao_e_respeita_a_lista(cfg) -> None:
    controlador = _controlador(fim_no_quadro=10_000)
    perguntas: list[str] = []

    async def nao(pergunta: str) -> bool:
        perguntas.append(pergunta)
        return False

    async def sim(_: str) -> bool:
        return True

    r = await REGISTRO.executar(
        "jogar_sozinho", {"jogo": "dino"}, SkillContext(cfg, confirmar=nao, agente=controlador)
    )
    assert not r.ok and not controlador.rodando
    assert "F12" in perguntas[0]

    r = await REGISTRO.executar(
        "jogar_sozinho", {"jogo": "fortnite"}, SkillContext(cfg, confirmar=sim, agente=controlador)
    )
    assert not r.ok and "nunca" in r.mensagem.lower()

    r = await REGISTRO.executar(
        "jogar_sozinho",
        {"jogo": "dinossauro"},
        SkillContext(cfg, confirmar=sim, agente=controlador),
    )
    assert r.ok and controlador.rodando
    r = await REGISTRO.executar("parar_jogo_sozinho", {}, SkillContext(cfg, agente=controlador))
    assert r.ok
    time.sleep(0.1)
    assert not controlador.rodando


async def test_pare_por_voz_para_o_agente(cfg) -> None:
    controlador = _controlador(fim_no_quadro=10_000)
    assistente = Assistente(
        cfg,
        LLMComFallback([ProvedorFalso("a", [])], dormir=sem_espera),
        servicos={"agente": controlador},
    )
    controlador.iniciar("dino")
    resposta = "".join([p async for p in assistente.responder("Jarvis, para")])
    assert resposta == "Parei de jogar, senhor."
    time.sleep(0.1)
    assert not controlador.rodando
    # Sem agente rodando, "para" continua sem resposta (só cala a fala).
    assert "".join([p async for p in assistente.responder("para")]) == ""


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("Jarvis, joga o dino", IntentLocal("jogar_sozinho", {"jogo": "dino"})),
        ("joga o jogo do dinossauro pra mim", IntentLocal("jogar_sozinho", {"jogo": "dino"})),
        ("vamos jogar forca", IntentLocal("iniciar_jogo", {"jogo": "forca"})),
    ],
)
def test_atalho_local_do_dino(frase: str, esperado: IntentLocal) -> None:
    assert detectar_intent(frase, {}) == esperado


def test_calibracao_e_imutavel_e_regiao_cobre_o_jogo() -> None:
    cal = Calibracao(y_chao=160, x_inicio=20, x_fim=640, x_frente_dino=63, escala=1.0)
    x0, y0, x1, y1 = cal.regiao()
    assert (x0, x1) == (20, 640) and y0 == 10 and y1 == 166
