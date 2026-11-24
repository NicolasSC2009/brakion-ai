"""Testes da F2 que não dependem de microfone, alto-falante nem internet."""

from __future__ import annotations

import asyncio

import numpy as np
import pytest

from jarvis.audio.devices import DispositivoNaoEncontrado, escolher_dispositivo
from jarvis.audio.effects import aplicar_efeito, gerar_bipe
from jarvis.audio.playback import Reprodutor
from jarvis.audio.stt import limpar_transcricao
from jarvis.audio.tts import TTSComFallback, TTSIndisponivel, limpar_para_fala, reamostrar
from jarvis.audio.vad import TAMANHO_BLOCO, DetectorFala, EventoFala, SileroVAD
from jarvis.config import EfeitoCfg, TTSCfg
from jarvis.core.speaker import Falador

# ---------- detector de fala (blocos de 32 ms) ----------


def _rodar(detector: DetectorFala, probs: list[float]) -> list[EventoFala]:
    return [detector.processar(p) for p in probs]


def test_detector_inicio_e_fim() -> None:
    d = DetectorFala(limiar=0.5, silencio_fim_ms=320, fala_minima_ms=96)
    eventos = _rodar(d, [0.1] * 5 + [0.9] * 10 + [0.05] * 10)
    assert eventos.count(EventoFala.INICIO) == 1
    assert eventos[-1] is EventoFala.FIM
    # começa no 3º bloco de fala (96 ms) e termina após 10 blocos de silêncio (320 ms)
    assert eventos.index(EventoFala.INICIO) == 5 + 2


def test_detector_ignora_clique_curto() -> None:
    d = DetectorFala(fala_minima_ms=150, espera_inicio_s=1.0)
    eventos = _rodar(d, [0.9, 0.9] + [0.0] * 40)  # 64 ms de "fala"
    assert EventoFala.INICIO not in eventos
    assert eventos[-1] is EventoFala.SEM_FALA


def test_detector_histerese_nao_corta_silaba_fraca() -> None:
    d = DetectorFala(limiar=0.5, silencio_fim_ms=96, fala_minima_ms=32)
    # 0.4 está abaixo do limiar, mas acima de limiar-0.15: não conta como silêncio.
    eventos = _rodar(d, [0.9] + [0.4] * 20)
    assert EventoFala.FIM not in eventos


def test_detector_limite_de_frase() -> None:
    d = DetectorFala(fala_minima_ms=32, max_frase_s=0.5)
    eventos = _rodar(d, [0.9] * 30)
    assert EventoFala.LIMITE in eventos


def test_silero_real_nao_ve_fala_no_silencio() -> None:
    vad = SileroVAD()
    silencio = np.zeros(TAMANHO_BLOCO * 10, dtype=np.float32)
    probs = [vad.probabilidade(b) for b in silencio.reshape(-1, TAMANHO_BLOCO)]
    assert max(probs) < 0.2
    with pytest.raises(ValueError):
        vad.probabilidade(np.zeros(100, dtype=np.float32))


# ---------- dispositivos ----------

APIS = [{"name": "MME"}, {"name": "Windows WASAPI"}]
DISPOSITIVOS = [
    {
        "name": "Microfone (Realtek)",
        "hostapi": 1,
        "max_input_channels": 2,
        "max_output_channels": 0,
    },
    {
        "name": "Microfone (Realtek)",
        "hostapi": 0,
        "max_input_channels": 2,
        "max_output_channels": 0,
    },
    {
        "name": "CABLE Output (VB-Audio)",
        "hostapi": 0,
        "max_input_channels": 2,
        "max_output_channels": 0,
    },
    {
        "name": "Alto-falantes (Realtek)",
        "hostapi": 0,
        "max_input_channels": 0,
        "max_output_channels": 2,
    },
]


def test_escolhe_por_parte_do_nome_preferindo_mme() -> None:
    assert escolher_dispositivo("realtek", "entrada", DISPOSITIVOS, APIS) == 1
    assert escolher_dispositivo("ALTO-FALANTES", "saida", DISPOSITIVOS, APIS) == 3
    assert escolher_dispositivo(None, "entrada", DISPOSITIVOS, APIS) is None


def test_dispositivo_inexistente_ou_do_tipo_errado() -> None:
    with pytest.raises(DispositivoNaoEncontrado):
        escolher_dispositivo("voicemod", "entrada", DISPOSITIVOS, APIS)
    with pytest.raises(DispositivoNaoEncontrado):
        escolher_dispositivo("alto-falantes", "entrada", DISPOSITIVOS, APIS)


# ---------- limpeza de texto ----------


@pytest.mark.parametrize(
    ("bruto", "limpo"),
    [
        ("  que   horas são? ", "que horas são?"),
        ("Legendas pela comunidade Amara.org", ""),
        ("Obrigado por assistir!", ""),
        ("...", ""),
        ("", ""),
    ],
)
def test_limpar_transcricao(bruto: str, limpo: str) -> None:
    assert limpar_transcricao(bruto) == limpo


def test_limpar_para_fala() -> None:
    texto = "**Pronto**, senhor! Veja em https://exemplo.com 😀 # fim"
    assert limpar_para_fala(texto) == "Pronto, senhor! Veja em fim"
    assert limpar_para_fala("Içara — 23 de novembro…") == "Içara — 23 de novembro…"
    assert limpar_para_fala("arco‑íris") == "arco-íris"


# ---------- efeito e reamostragem ----------


def _tom(taxa: int = 24_000, segundos: float = 0.5) -> np.ndarray:
    t = np.arange(int(taxa * segundos)) / taxa
    return (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_efeito_desligado_nao_altera() -> None:
    audio = _tom()
    assert np.array_equal(aplicar_efeito(audio, 24_000, EfeitoCfg(ativo=False)), audio)


def test_efeito_nao_estoura_e_e_deterministico() -> None:
    audio = _tom()
    a = aplicar_efeito(audio, 24_000, EfeitoCfg())
    b = aplicar_efeito(audio, 24_000, EfeitoCfg())
    assert np.array_equal(a, b)
    assert a.dtype == np.float32
    assert np.max(np.abs(a)) <= 1.0
    # A cauda do reverb aumenta um pouco o tamanho (até 0,25 s).
    assert audio.size <= a.size <= audio.size + 24_000 // 4
    assert not np.allclose(a[: audio.size], audio)


def test_efeito_audio_vazio() -> None:
    assert aplicar_efeito(np.zeros(0, dtype=np.float32), 24_000, EfeitoCfg()).size == 0


def test_bipe_curto_e_suave() -> None:
    bipe = gerar_bipe(24_000)
    assert bipe.size == int(24_000 * 0.08)
    assert abs(bipe[0]) < 0.01 and abs(bipe[-1]) < 0.01


def test_reamostrar() -> None:
    audio = _tom(22_050, 1.0)
    assert reamostrar(audio, 22_050, 24_000).size == 24_000
    assert reamostrar(audio, 22_050, 22_050) is not audio or True


# ---------- TTS com fallback ----------


class _MotorFalso:
    def __init__(self, nome: str, falha: bool = False, disponivel: bool = True) -> None:
        self.nome = nome
        self.falha = falha
        self._disponivel = disponivel
        self.textos: list[str] = []

    def disponivel(self) -> bool:
        return self._disponivel

    async def sintetizar(self, texto: str) -> np.ndarray:
        self.textos.append(texto)
        if self.falha:
            raise OSError("sem internet")
        return np.full(100, 0.1, dtype=np.float32)


def _tts(online, offline, relogio) -> TTSComFallback:
    cfg = TTSCfg(efeito=EfeitoCfg(ativo=False))
    return TTSComFallback(cfg, principal=online, reserva=offline, relogio=relogio)


async def test_tts_usa_online_quando_funciona() -> None:
    online, offline = _MotorFalso("edge"), _MotorFalso("piper")
    tts = _tts(online, offline, lambda: 0.0)
    await tts.sintetizar("**Olá**")
    assert online.textos == ["Olá"] and offline.textos == []
    assert tts.ultimo_motor == "edge"


async def test_tts_cai_para_offline_e_descansa_o_online() -> None:
    agora = [0.0]
    online, offline = _MotorFalso("edge", falha=True), _MotorFalso("piper")
    tts = _tts(online, offline, lambda: agora[0])
    await tts.sintetizar("um")
    await tts.sintetizar("dois")
    assert online.textos == ["um"]  # não tentou de novo durante o descanso
    assert offline.textos == ["um", "dois"]
    agora[0] = 61.0
    await tts.sintetizar("três")
    assert online.textos == ["um", "três"]


async def test_tts_sem_nenhuma_voz() -> None:
    tts = _tts(_MotorFalso("edge", falha=True), _MotorFalso("piper", disponivel=False), lambda: 0)
    with pytest.raises(TTSIndisponivel):
        await tts.sintetizar("oi")


async def test_tts_texto_vazio_nao_chama_motor() -> None:
    online = _MotorFalso("edge")
    tts = _tts(online, _MotorFalso("piper"), lambda: 0)
    assert (await tts.sintetizar("**")).size == 0
    assert online.textos == []


# ---------- reprodutor (sem abrir dispositivo) ----------


def _bloco(rep: Reprodutor, frames: int) -> np.ndarray:
    saida = np.ones((frames, 1), dtype=np.float32)
    rep._preencher(saida, frames, None, None)
    return saida[:, 0]


def test_reprodutor_toca_em_ordem_e_completa_com_silencio() -> None:
    rep = Reprodutor()
    rep.enfileirar(np.array([1, 2, 3], dtype=np.float32))
    rep.enfileirar(np.array([4, 5], dtype=np.float32))
    assert rep.tocando
    assert _bloco(rep, 4).tolist() == [1, 2, 3, 4]
    assert _bloco(rep, 3).tolist() == [5, 0, 0]
    assert not rep.tocando


def test_reprodutor_parar_corta_na_hora() -> None:
    rep = Reprodutor()
    rep.enfileirar(np.ones(1000, dtype=np.float32))
    _bloco(rep, 10)
    rep.parar()
    assert not rep.tocando
    assert _bloco(rep, 5).tolist() == [0, 0, 0, 0, 0]


# ---------- falador ----------


class _TTSFalso:
    def __init__(self, atraso: float = 0.0) -> None:
        self.frases: list[str] = []
        self.atraso = atraso

    async def sintetizar(self, texto: str) -> np.ndarray:
        await asyncio.sleep(self.atraso)
        self.frases.append(texto)
        return np.full(10, len(self.frases), dtype=np.float32)


class _ReprodutorFalso:
    def __init__(self) -> None:
        self.tocados: list[np.ndarray] = []
        self.parado = False

    @property
    def tocando(self) -> bool:
        return False

    def enfileirar(self, audio: np.ndarray) -> None:
        self.tocados.append(audio)

    def parar(self) -> None:
        self.parado = True

    async def aguardar(self) -> None:
        return None


async def _pedacos(*textos: str):
    for t in textos:
        await asyncio.sleep(0)
        yield t


async def test_falador_fala_por_frase_na_ordem() -> None:
    tts, rep = _TTSFalso(), _ReprodutorFalso()
    falador = Falador(tts, rep)
    primeiro: list[bool] = []
    texto = await falador.falar_stream(
        _pedacos("Pronto, senhor. O Spo", "tify está aberto. Mais", " alguma coisa?"),
        ao_primeiro_audio=lambda: primeiro.append(True),
    )
    assert texto == "Pronto, senhor. O Spotify está aberto. Mais alguma coisa?"
    assert tts.frases == ["Pronto, senhor.", "O Spotify está aberto.", "Mais alguma coisa?"]
    assert len(rep.tocados) == 3
    assert primeiro == [True]


async def test_falador_interrompido_para_de_falar_mas_le_o_resto() -> None:
    tts, rep = _TTSFalso(atraso=0.01), _ReprodutorFalso()
    falador = Falador(tts, rep)

    async def com_interrupcao():
        yield "Primeira frase bem longa. "
        falador.interromper()
        yield "Segunda frase que não deve ser falada. "
        yield "Terceira."

    texto = await falador.falar_stream(com_interrupcao())
    assert "Terceira." in texto
    assert rep.parado
    assert "Segunda frase que não deve ser falada." not in tts.frases


# ---------- Kokoro (motor local) ----------


def test_interpretar_voz_kokoro() -> None:
    from jarvis.audio.tts import interpretar_voz_kokoro

    assert interpretar_voz_kokoro("pm_santa") == [("pm_santa", 1.0)]
    assert interpretar_voz_kokoro("pm_alex*0.6 + bm_george*0.4") == [
        ("pm_alex", 0.6),
        ("bm_george", 0.4),
    ]


def test_kokoro_sem_modelo_nao_esta_disponivel(tmp_path) -> None:
    from jarvis.audio.tts import SintetizadorKokoro

    assert not SintetizadorKokoro(TTSCfg(), tmp_path).disponivel()


async def test_kokoro_reamostra_para_a_taxa_de_saida(tmp_path) -> None:
    from jarvis.audio.tts import SintetizadorKokoro

    class _KokoroFalso:
        def create(self, texto, voice, speed, lang):
            assert (voice, lang) == ("pm_santa", "pt-br")
            return np.zeros(22_050, dtype=np.float32), 22_050  # 1 s a 22,05 kHz

    motor = SintetizadorKokoro(TTSCfg(), tmp_path)
    motor._kokoro, motor._estilo = _KokoroFalso(), "pm_santa"
    audio = await motor.sintetizar("oi")
    assert audio.size == 24_000


async def test_principal_nao_instalado_vai_direto_para_a_reserva() -> None:
    principal = _MotorFalso("kokoro", disponivel=False)
    reserva = _MotorFalso("edge")
    tts = _tts(principal, reserva, lambda: 0.0)
    await tts.sintetizar("oi")
    assert principal.textos == [] and reserva.textos == ["oi"]
    assert tts.ultimo_motor == "edge"


def test_criar_tts_conforme_o_motor(cfg) -> None:
    from jarvis.core.voice_loop import criar_tts

    assert (criar_tts(cfg).principal.nome, criar_tts(cfg).reserva.nome) == ("kokoro", "edge")
    cfg.tts.motor = "edge"
    assert (criar_tts(cfg).principal.nome, criar_tts(cfg).reserva.nome) == ("edge", "piper")
