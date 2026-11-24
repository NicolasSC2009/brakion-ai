"""Modo economia: o que o Jarvis solta ao descansar e recarrega ao acordar."""

from __future__ import annotations

import numpy as np

from jarvis.core import economia
from jarvis.core.economia import ModoEconomia


class _Modelo:
    def __init__(self) -> None:
        self.carregado = True
        self.chamadas: list[str] = []

    def descarregar(self) -> None:
        self.carregado = False
        self.chamadas.append("descarregar")

    async def carregar_async(self) -> None:
        self.carregado = True
        self.chamadas.append("carregar")

    async def sintetizar(self, texto: str) -> np.ndarray:
        self.carregado = True
        self.chamadas.append(f"sintetizar:{texto}")
        return np.zeros(1, np.float32)


async def test_entrar_solta_modelos_e_baixa_prioridade(monkeypatch) -> None:
    liberados = []

    async def liberar(base, modelo):
        liberados.append(modelo)
        return True

    monkeypatch.setattr(economia, "liberar_ollama", liberar)
    stt, tts, prioridades = _Modelo(), _Modelo(), []
    modo = ModoEconomia(stt, tts, ("http://x/v1", "qwen2.5:7b"), prioridades.append)
    await modo.entrar()
    await modo.entrar()  # repetir não faz nada
    assert not stt.carregado and not tts.carregado
    assert stt.chamadas == ["descarregar"] and liberados == ["qwen2.5:7b"]
    assert prioridades == [True]

    await modo.sair()
    assert stt.carregado and tts.carregado and prioridades == [True, False]
    assert tts.chamadas == ["descarregar", "sintetizar:Pronto."]


async def test_falha_num_passo_nao_derruba_os_outros(monkeypatch) -> None:
    class Quebrado(_Modelo):
        def descarregar(self) -> None:
            raise RuntimeError("x")

    def prioridade_quebrada(baixa: bool) -> None:
        raise PermissionError

    stt, tts = Quebrado(), _Modelo()
    modo = ModoEconomia(stt, tts, None, prioridade_quebrada)
    await modo.entrar()
    assert modo.ativo and not tts.carregado
    await modo.sair()
    assert not modo.ativo and tts.carregado


async def test_ollama_fechado_nao_e_erro() -> None:
    assert await economia.liberar_ollama("http://127.0.0.1:9/v1", "qwen2.5:7b") is False


def test_whisper_e_kokoro_sabem_se_soltar(cfg, tmp_path) -> None:
    from jarvis.audio.stt import TranscritorWhisper
    from jarvis.audio.tts import SintetizadorKokoro, TTSComFallback

    stt = TranscritorWhisper(cfg.stt, tmp_path)
    stt._modelo = object()
    stt.descarregar()
    assert not stt.carregado
    kokoro = SintetizadorKokoro(cfg.tts, tmp_path)
    kokoro._kokoro = object()
    TTSComFallback(cfg.tts, kokoro, _Modelo()).descarregar()
    assert kokoro._kokoro is None
