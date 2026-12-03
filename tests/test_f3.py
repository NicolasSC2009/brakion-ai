"""F3: estados, ativação, wake word, portão de eco, microfone contínuo e orquestração."""

from __future__ import annotations

import asyncio

import numpy as np
import pytest

from jarvis.audio.bargein import PortaoEco
from jarvis.audio.capture import Microfone
from jarvis.audio.playback import Reprodutor
from jarvis.audio.wakeword import QUADRO, DetectorWakeWord
from jarvis.brain.llm import LLMComFallback, TextoParcial
from jarvis.config import VADCfg
from jarvis.core.activation import ComandoAtivacao, detectar_comando_ativacao
from jarvis.core.intents import detectar_intent, normalizar_comando
from jarvis.core.state import Ativacao, Estado, MaquinaEstados, TransicaoInvalida
from jarvis.core.voice_loop import Componentes, Pedido, SessaoVoz
from tests.conftest import ProvedorFalso, sem_espera

# ================= atalhos =================


@pytest.mark.parametrize(
    ("texto", "mods", "tecla"),
    [
        ("ctrl+alt+j", 0x4000 | 0x2 | 0x1, ord("J")),
        ("Ctrl + Alt + K", 0x4000 | 0x2 | 0x1, ord("K")),
        ("shift+f12", 0x4000 | 0x4, 0x7B),
        ("win+space", 0x4000 | 0x8, 0x20),
        ("ctrl+1", 0x4000 | 0x2, ord("1")),
    ],
)
def test_interpretar_atalho(texto: str, mods: int, tecla: int) -> None:
    from jarvis.core.hotkeys import interpretar_atalho

    assert interpretar_atalho(texto) == (mods, tecla)


@pytest.mark.parametrize("texto", ["", "ctrl+alt", "ctrl+j+k", "ctrl+tecla_que_nao_existe", "f30"])
def test_atalho_invalido(texto: str) -> None:
    from jarvis.core.hotkeys import AtalhoInvalido, interpretar_atalho

    with pytest.raises(AtalhoInvalido):
        interpretar_atalho(texto)


# ================= máquina de estados =================


def test_ciclo_normal_e_observadores() -> None:
    m = MaquinaEstados()
    vistos: list[tuple[Estado, Ativacao]] = []
    m.ao_mudar(lambda e, a: vistos.append((e, a)))
    for e in (Estado.OUVINDO, Estado.PENSANDO, Estado.FALANDO, Estado.OCIOSO):
        m.mudar(e)
    assert [v[0] for v in vistos] == [
        Estado.OUVINDO,
        Estado.PENSANDO,
        Estado.FALANDO,
        Estado.OCIOSO,
    ]
    m.mudar(Estado.OCIOSO)  # mesma: não avisa de novo
    assert len(vistos) == 4


@pytest.mark.parametrize(
    ("de", "para"),
    [(Estado.OCIOSO, Estado.PENSANDO), (Estado.OUVINDO, Estado.FALANDO)],
)
def test_transicoes_invalidas(de: Estado, para: Estado) -> None:
    m = MaquinaEstados()
    m.estado = de
    with pytest.raises(TransicaoInvalida):
        m.mudar(para)


def test_barge_in_e_confirmacao_sao_permitidos() -> None:
    m = MaquinaEstados()
    m.estado = Estado.FALANDO
    m.mudar(Estado.OUVINDO)  # barge-in
    m.estado = Estado.PENSANDO
    m.mudar(Estado.OUVINDO)  # confirmação por voz


def test_mudar_ativacao_volta_para_ocioso() -> None:
    m = MaquinaEstados()
    m.estado = Estado.FALANDO
    m.mudar_ativacao(Ativacao.DORMINDO)
    assert (m.estado, m.ativacao) == (Estado.OCIOSO, Ativacao.DORMINDO)


# ================= comandos de ativação =================


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("Jarvis, pode descansar.", ComandoAtivacao.DORMIR),
        ("vai dormir um pouco", ComandoAtivacao.DORMIR),
        ("Ei Jarvis, modo descanso", ComandoAtivacao.DORMIR),
        ("pode desativar", ComandoAtivacao.DORMIR),
        ("Jarvis, desligar escuta", ComandoAtivacao.DESLIGAR_ESCUTA),
        ("desliga o microfone", ComandoAtivacao.DESLIGAR_ESCUTA),
        ("para de me ouvir", ComandoAtivacao.DESLIGAR_ESCUTA),
        ("Hey Jarvis, acorda!", ComandoAtivacao.ACORDAR),
        ("Hei Jarvis, pode voltar", ComandoAtivacao.ACORDAR),
        ("estou de volta", ComandoAtivacao.ACORDAR),
    ],
)
def test_comandos_de_ativacao(frase: str, esperado: ComandoAtivacao) -> None:
    assert detectar_comando_ativacao(frase) is esperado


@pytest.mark.parametrize(
    "frase",
    [
        "que horas são",
        "desativa o wi-fi",
        "como eu faço para dormir melhor",
        "acorda a minha irmã às sete",
        "",
    ],
)
def test_frases_comuns_nao_mudam_ativacao(frase: str) -> None:
    assert detectar_comando_ativacao(frase) is None


@pytest.mark.parametrize(
    "frase", ["Hey Jarvis, que horas são?", "Ei, Jarvis. Que horas são", "jarvis que horas são"]
)
def test_wake_word_no_texto_nao_atrapalha_atalho_local(frase: str) -> None:
    assert normalizar_comando(frase) == "que horas sao"
    assert detectar_intent(frase, {}) is not None


def test_normalizar_nao_corta_palavras_parecidas() -> None:
    assert normalizar_comando("jarvisson é meu sobrenome") == "jarvisson e meu sobrenome"
    assert normalizar_comando("Jarvis") == ""


# ================= wake word =================


class _ModeloFalso:
    def __init__(self, notas: list[float]) -> None:
        self.notas = list(notas)
        self.quadros = 0
        self.resets = 0

    def predict(self, quadro: np.ndarray) -> dict[str, float]:
        assert quadro.dtype == np.int16 and quadro.size == QUADRO
        self.quadros += 1
        return {"hey_jarvis": self.notas.pop(0) if self.notas else 0.0}

    def reset(self) -> None:
        self.resets += 1


def test_wake_word_junta_blocos_de_512_em_quadros_de_1280() -> None:
    modelo = _ModeloFalso([0.1, 0.9])
    detector = DetectorWakeWord(modelo, limiar=0.5)
    bloco = np.zeros(512, dtype=np.float32)
    notas = [detector.alimentar(bloco) for _ in range(5)]  # 2560 amostras = 2 quadros
    assert modelo.quadros == 2
    assert notas == [0.0, 0.0, 0.1, 0.0, 0.9]
    assert detector.detectou(0.9) and not detector.detectou(0.49)
    detector.reiniciar()
    assert modelo.resets == 1


# ================= portão de eco =================


def _rodar_portao(portao: PortaoEco, blocos: list[tuple[float, float, float]]) -> list[bool]:
    return [portao.processar(*b) for b in blocos]


def test_portao_nao_dispara_com_eco_alto_nem_na_primeira_fala() -> None:
    # Regressão: com ganho inicial 0, o eco da primeira fala passava direto.
    portao = PortaoEco(fala_minima_ms=96)
    # Eco: o VAD acha que é fala (0.95), o mic tem 30% da energia tocada.
    eco = [(0.95, 0.3 * 0.1, 0.1)] * 100
    assert not any(_rodar_portao(portao, eco))
    assert portao.calibrado
    assert portao.ganho_eco == pytest.approx(0.3, rel=0.2)


def test_portao_dispara_com_voz_bem_acima_do_eco() -> None:
    portao = PortaoEco(fala_minima_ms=96, margem_db=6)
    _rodar_portao(portao, [(0.2, 0.03, 0.1)] * 50)  # aprende o eco com o usuário calado
    resultado = _rodar_portao(portao, [(0.95, 0.2, 0.1)] * 4)  # voz ~6x acima do eco
    assert resultado == [False, False, True, True]


def test_portao_nao_dispara_antes_de_calibrar() -> None:
    portao = PortaoEco(fala_minima_ms=32, ms_aprendizado=500)
    assert not any(_rodar_portao(portao, [(0.95, 0.5, 0.1)] * 15))  # 480 ms
    assert not portao.calibrado


def test_portao_com_fone_sem_eco_usa_o_piso() -> None:
    portao = PortaoEco(fala_minima_ms=64, piso_rms=0.003)
    _rodar_portao(portao, [(0.1, 0.0002, 0.1)] * 20)  # fone: quase nada volta
    assert portao.ganho_eco < 0.01
    assert _rodar_portao(portao, [(0.9, 0.001, 0.1)] * 5) == [False] * 5  # baixo demais
    assert _rodar_portao(portao, [(0.9, 0.02, 0.1)] * 2) == [False, True]


def test_portao_fala_curta_nao_dispara() -> None:
    portao = PortaoEco(fala_minima_ms=250)
    _rodar_portao(portao, [(0.1, 0.0002, 0.1)] * 20)
    blocos = [(0.9, 0.2, 0.0)] * 5 + [(0.1, 0.0, 0.0)] + [(0.9, 0.2, 0.0)] * 5
    assert not any(_rodar_portao(portao, blocos))


# ================= reprodutor: energia tocada =================


def test_energia_recente() -> None:
    rep = Reprodutor()
    agora = [100.0]
    rep._relogio = lambda: agora[0]
    rep.enfileirar(np.full(480, 0.5, dtype=np.float32))
    rep._preencher(np.zeros((480, 1), np.float32), 480, None, None)
    assert rep.energia_recente() == pytest.approx(0.5)
    agora[0] = 101.0
    assert rep.energia_recente(janela_s=0.3) == 0.0


# ================= microfone contínuo =================


class _VADRoteiro:
    """VAD falso: a 'probabilidade' é o próprio valor do bloco."""

    def reiniciar(self) -> None: ...

    def probabilidade(self, bloco: np.ndarray) -> float:
        return float(bloco[0])


def _b(valor: float) -> np.ndarray:
    return np.full(512, valor, dtype=np.float32)


VAD_RAPIDO = VADCfg(fala_minima_ms=64, silencio_fim_ms=96, espera_inicio_s=2, pre_roll_ms=64)


def test_distribuir_entrega_a_todos_e_numera() -> None:
    mic = Microfone()
    a, b = mic.assinar(), mic.assinar()
    mic.distribuir(_b(0.1))
    mic.distribuir(_b(0.2))
    assert [a.get_nowait()[0], a.get_nowait()[0]] == [1, 2]
    assert b.qsize() == 2
    mic.cancelar(b)
    mic.distribuir(_b(0.3))
    assert b.qsize() == 2


async def test_gravar_frase_com_audio_inicial_sem_duplicar() -> None:
    mic = Microfone()

    async def alimentar() -> None:
        await asyncio.sleep(0)
        # 3 e 4 já vieram no áudio inicial: precisam ser ignorados ao vivo.
        for numero, valor in [(3, 0.9), (4, 0.9), (5, 0.9), (6, 0.0), (7, 0.0), (8, 0.0)]:
            mic._contador = numero - 1
            mic.distribuir(_b(valor))
            await asyncio.sleep(0)

    inicial = [(3, _b(0.9)), (4, _b(0.9))]
    tarefa = asyncio.create_task(alimentar())
    audio = await mic.gravar_frase(_VADRoteiro(), VAD_RAPIDO, audio_inicial=inicial)
    await tarefa
    assert audio is not None
    # 3 blocos de fala (3, 4, 5) + 3 de silêncio até o fim
    assert audio.size == 512 * 6
    assert mic._assinantes == []


async def test_gravar_frase_encerrada_pelo_atalho_aproveita_o_que_ouviu() -> None:
    mic = Microfone()
    encerrar = asyncio.Event()

    async def alimentar() -> None:
        for _ in range(4):
            await asyncio.sleep(0)
            mic.distribuir(_b(0.9))
        await asyncio.sleep(0)
        encerrar.set()

    tarefa = asyncio.create_task(alimentar())
    audio = await mic.gravar_frase(_VADRoteiro(), VAD_RAPIDO, encerrar)
    await tarefa
    assert audio is not None and audio.size >= 512 * 2


# ================= orquestração da sessão =================


class _ReprodutorFalso:
    taxa = 24_000

    def __init__(self) -> None:
        self.tocando = False
        self.tocados: list[np.ndarray] = []

    def enfileirar(self, audio: np.ndarray) -> None:
        self.tocados.append(audio)

    def parar(self) -> None:
        self.tocando = False

    async def aguardar(self) -> None:
        return None

    def energia_recente(self, janela_s: float = 0.3) -> float:
        return 0.1 if self.tocando else 0.0


class _TTSFalso:
    async def sintetizar(self, texto: str) -> np.ndarray:
        return np.zeros(10, np.float32)


class _STTFalso:
    def __init__(self, textos: list[str]) -> None:
        self.textos = list(textos)
        self.carregado = True

    async def transcrever(self, audio: np.ndarray, vocabulario: str | None = None) -> str:
        self.vocabularios = [*getattr(self, "vocabularios", []), vocabulario]
        return self.textos.pop(0)


class _MicrofoneFalso(Microfone):
    def __init__(self) -> None:
        super().__init__()
        self.fechado = False
        self.gravacoes: list[list] = []

    def fechar(self) -> None:
        self.fechado = True

    async def gravar_frase(self, vad, cfg, encerrar=None, audio_inicial=()) -> np.ndarray:
        self.gravacoes.append(list(audio_inicial))
        return np.zeros(16_000, np.float32)


class _VADFixo:
    def __init__(self, prob: float = 0.0) -> None:
        self.prob = prob

    def reiniciar(self) -> None: ...

    def probabilidade(self, bloco: np.ndarray) -> float:
        return self.prob


class _EconomiaFalsa:
    def __init__(self) -> None:
        self.ativo = False
        self.passos: list[str] = []

    async def entrar(self) -> None:
        self.ativo = True
        self.passos.append("entrar")

    async def sair(self) -> None:
        self.ativo = False
        self.passos.append("sair")


@pytest.fixture
def montar(cfg):
    def _montar(textos: list[str], respostas_llm=(), notas_wake=(), prob_barge=0.0):
        provedor = ProvedorFalso("a", [[TextoParcial(r)] for r in respostas_llm])
        wake = DetectorWakeWord(_ModeloFalso(list(notas_wake)), 0.5) if notas_wake else None
        comp = Componentes(
            microfone=_MicrofoneFalso(),
            reprodutor=_ReprodutorFalso(),
            vad_gravacao=_VADFixo(),
            vad_barge_in=_VADFixo(prob_barge),
            stt=_STTFalso(textos),
            tts=_TTSFalso(),
            wake=wake,
            llm=LLMComFallback([provedor], dormir=sem_espera),
        )
        sessao = SessaoVoz(cfg, comp)
        sessao.economia = _EconomiaFalsa()
        return sessao, provedor

    return _montar


async def test_descansar_economiza_e_hey_jarvis_ja_acorda(montar, capsys) -> None:
    sessao, provedor = montar(["pode descansar"])
    await sessao.atender(Pedido("wake"))
    assert sessao.maquina.ativacao is Ativacao.DORMINDO
    assert sessao.economia.ativo and sessao.economia.passos == ["entrar"]

    # Descansando, a wake word sozinha acorda: nem grava nem transcreve nada
    # (o Whisper está fora da memória). Antes era preciso dizer também "acorda".
    await sessao.atender(Pedido("wake"))
    assert sessao.maquina.ativacao is Ativacao.ATIVO
    assert sessao.economia.passos == ["entrar", "sair"]
    assert sessao.comp.stt.textos == []  # só a primeira frase foi transcrita
    assert "De volta" in capsys.readouterr().out
    assert provedor.chamadas == []  # nada disso passou pelo LLM


async def test_desligar_escuta_tambem_economiza(montar) -> None:
    sessao, _ = montar(["Jarvis, desligar escuta"])
    await sessao.atender(Pedido("atalho"))
    assert sessao.economia.passos == ["entrar"]
    sessao._iniciar_escuta = lambda: None  # não abre o microfone de verdade no teste
    await sessao.ativar()
    assert sessao.economia.passos == ["entrar", "sair"] and not sessao.economia.ativo


async def test_desligar_escuta_fecha_o_microfone(montar) -> None:
    sessao, _ = montar(["Jarvis, desligar escuta"])
    await sessao.atender(Pedido("atalho"))
    assert sessao.maquina.ativacao is Ativacao.DESLIGADO
    assert sessao.microfone.fechado
    sessao.ao_apertar_falar()  # desligado: o atalho de falar não faz nada
    assert sessao._pedidos.empty()


async def test_pergunta_normal_vai_para_o_llm(montar) -> None:
    sessao, provedor = montar(["me conta uma curiosidade"], respostas_llm=["Claro, senhor."])
    await sessao.atender(Pedido("atalho"))
    assert len(provedor.chamadas) == 1
    assert sessao.maquina.estado is Estado.OCIOSO


async def test_wake_word_no_ocioso_gera_um_pedido_so(montar) -> None:
    sessao, _ = montar([], notas_wake=[0.9, 0.9, 0.9])
    for numero in range(1, 8):
        sessao.analisar_bloco(numero, np.zeros(512, np.float32))
    assert sessao._pedidos.qsize() == 1
    pedido = sessao._pedidos.get_nowait()
    assert pedido.origem == "wake" and pedido.desde is not None


async def test_wake_word_dormindo_tambem_pede_para_ouvir(montar) -> None:
    sessao, _ = montar([], notas_wake=[0.9])
    sessao.maquina.mudar_ativacao(Ativacao.DORMINDO)
    for numero in range(1, 4):
        sessao.analisar_bloco(numero, np.zeros(512, np.float32))
    assert sessao._pedidos.qsize() == 1


async def test_barge_in_interrompe_e_leva_o_comeco_da_frase(montar) -> None:
    sessao, _ = montar([], prob_barge=0.95)
    sessao.reprodutor.tocando = True
    sessao.maquina.estado = Estado.FALANDO
    calado = np.full(512, 0.0002, np.float32)
    voz = np.full(512, 0.2, np.float32)
    for numero in range(1, 21):  # ~640 ms de fala do Jarvis com você calado
        sessao.analisar_bloco(numero, calado)
    assert sessao._pedidos.empty()
    for numero in range(21, 50):
        sessao._recentes.append((numero, voz))
        sessao.analisar_bloco(numero, voz)
        if not sessao._pedidos.empty():
            break
    pedido = sessao._pedidos.get_nowait()
    assert pedido.origem == "barge"
    assert len(pedido.audio_inicial) > 0
    assert not sessao.reprodutor.tocando  # a fala foi cortada


async def test_sem_barge_in_quando_desativado_no_config(montar) -> None:
    sessao, _ = montar([], prob_barge=0.95)
    sessao.cfg.barge_in.vad = False
    sessao.reprodutor.tocando = True
    sessao.maquina.estado = Estado.FALANDO
    for numero in range(1, 30):
        sessao.analisar_bloco(numero, np.full(512, 0.2, np.float32))
    assert sessao._pedidos.empty()


async def test_atalho_de_ativacao_alterna(montar) -> None:
    sessao, _ = montar([])
    sessao.ao_apertar_ativacao()
    await asyncio.sleep(0.01)
    assert sessao.maquina.ativacao is Ativacao.DORMINDO
    sessao.ao_apertar_ativacao()
    await asyncio.sleep(0.01)
    assert sessao.maquina.ativacao is Ativacao.ATIVO


async def test_nao_entendeu(montar) -> None:
    sessao, provedor = montar([""])
    await sessao.atender(Pedido("atalho"))
    assert provedor.chamadas == []
    assert sessao.maquina.estado is Estado.OCIOSO


@pytest.mark.parametrize(
    "frase",
    [
        "Spike, que horas são?",
        "Brakion, que horas são?",
        "Ei Spaik, que horas são",
        "Hey Jarvis, que horas são",
        "Espaique que horas são",
    ],
)
def test_comandos_aceitam_spike_variacoes_e_jarvis(frase: str) -> None:
    from jarvis.config import AssistenteCfg

    # Com outro nome (ex.: Brakion) e os jeitos que o Whisper escreve: "Jarvis" sempre vale.
    chamadas = AssistenteCfg(nome="Brakion", apelidos=["spike", "spaik", "espaique"]).chamadas
    assert normalizar_comando(frase, chamadas) == "que horas sao"
    assert detectar_intent(frase, {}, chamadas) is not None


# ================= "Jarvis, se desliga" =================


@pytest.mark.parametrize(
    "frase",
    ["Jarvis, pode se desligar", "jarvis se desliga", "encerra", "fecha o jarvis", "desliga você"],
)
def test_frases_de_encerrar(frase: str) -> None:
    assert detectar_comando_ativacao(frase, "Jarvis") is ComandoAtivacao.ENCERRAR


@pytest.mark.parametrize(
    "frase",
    ["desliga o computador", "desliga", "fecha o chrome", "encerra o jogo", "desliga a escuta"],
)
def test_frases_que_nao_encerram(frase: str) -> None:
    assert detectar_comando_ativacao(frase, "Jarvis") is not ComandoAtivacao.ENCERRAR


async def test_encerrar_so_com_sim_explicito(montar) -> None:
    sessao, provedor = montar(["Jarvis, pode se desligar", "não"])
    eventos: list[str] = []
    sessao.eventos.assinar(lambda tipo, _dados: eventos.append(tipo))
    await sessao.atender(Pedido("wake"))
    assert not sessao.encerrado and "encerrar" not in eventos

    sessao, provedor = montar(["fecha o jarvis", "sim"])
    sessao.eventos.assinar(lambda tipo, _dados: eventos.append(tipo))
    await sessao.atender(Pedido("wake"))
    assert sessao.encerrado and "encerrar" in eventos
    assert provedor.chamadas == []  # não passa pelo LLM


async def test_confirmacao_por_voz_manda_dica_de_sim_e_nao(montar) -> None:
    from jarvis.core.voice_loop import DICA_CONFIRMACAO

    sessao, _ = montar(["fecha o jarvis", "sim"])
    await sessao.atender(Pedido("wake"))
    assert sessao.comp.stt.vocabularios == [None, DICA_CONFIRMACAO]
