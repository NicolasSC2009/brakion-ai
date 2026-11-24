"""Reconhecimento pelo Whisper do Groq, com o Whisper do PC de reserva."""

from __future__ import annotations

import io
import wave

import httpx
import numpy as np
import pytest

from jarvis.audio.stt import (
    STTComFallback,
    TranscritorNuvem,
    TranscritorWhisper,
    montar_prompt,
    para_wav,
)
from jarvis.config import ProvedorCfg, Segredos

AUDIO = np.zeros(16000, np.float32)


class ClienteFalso:
    def __init__(self, respostas: list) -> None:
        self.respostas = list(respostas)
        self.pedidos: list[dict] = []

    async def post(self, url, headers, data, files):
        self.pedidos.append({"url": url, "headers": headers, "data": data, "files": files})
        item = self.respostas.pop(0)
        if isinstance(item, Exception):
            raise item
        return httpx.Response(200, json={"text": item}, request=httpx.Request("POST", url))


class LocalFalso:
    def __init__(self) -> None:
        self.carregado = False
        self.chamadas: list[str | None] = []

    def carregar(self) -> None:
        self.carregado = True

    def descarregar(self) -> None:
        self.carregado = False

    async def transcrever(self, audio, vocabulario=None) -> str:
        self.carregado = True
        self.chamadas.append(vocabulario)
        return "texto do PC"


def _nuvem(cliente, chave="gsk-teste") -> TranscritorNuvem:
    return TranscritorNuvem(
        "https://api.groq.com/openai/v1/",
        chave,
        "whisper-large-v3-turbo",
        "pt",
        "Jarvis.",
        5,
        cliente,
    )


class Relogio:
    def __init__(self) -> None:
        self.agora = 100.0

    def __call__(self) -> float:
        return self.agora


async def test_manda_a_frase_para_o_groq() -> None:
    cliente = ClienteFalso(["  Abre o projeto DangerMap. "])
    texto = await _nuvem(cliente).transcrever(AUDIO, "Sim. Não.")
    assert texto == "Abre o projeto DangerMap."
    pedido = cliente.pedidos[0]
    assert pedido["url"] == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert pedido["headers"] == {"Authorization": "Bearer gsk-teste"}
    assert (
        pedido["data"]["model"] == "whisper-large-v3-turbo" and pedido["data"]["language"] == "pt"
    )
    assert pedido["data"]["prompt"] == "Sim. Não."  # a dica do momento vence a fixa
    _nome, conteudo, tipo = pedido["files"]["file"]
    assert tipo == "audio/wav" and conteudo[:4] == b"RIFF"


async def test_alucinacao_da_nuvem_tambem_e_limpa() -> None:
    texto = await _nuvem(ClienteFalso(["Legendas pela comunidade Amara.org"])).transcrever(AUDIO)
    assert texto == ""


async def test_falha_na_nuvem_usa_o_pc_e_descansa_um_minuto() -> None:
    relogio = Relogio()
    cliente = ClienteFalso([httpx.ConnectError("sem internet"), "voltou"])
    local = LocalFalso()
    stt = STTComFallback(_nuvem(cliente), local, relogio)

    assert await stt.transcrever(AUDIO) == "texto do PC" and stt.ultimo_motor == "local"
    assert await stt.transcrever(AUDIO) == "texto do PC"  # descansando: nem tenta a nuvem
    assert len(cliente.pedidos) == 1

    relogio.agora += STTComFallback.DESCANSO_S + 1
    assert await stt.transcrever(AUDIO) == "voltou" and stt.ultimo_motor == "groq"


async def test_limite_do_groq_tambem_cai_para_o_pc() -> None:
    erro = httpx.HTTPStatusError(
        "429", request=httpx.Request("POST", "x"), response=httpx.Response(429)
    )
    stt = STTComFallback(_nuvem(ClienteFalso([erro])), LocalFalso(), Relogio())
    assert await stt.transcrever(AUDIO) == "texto do PC"


def test_com_a_nuvem_o_whisper_do_pc_nao_ocupa_memoria() -> None:
    local = LocalFalso()
    stt = STTComFallback(_nuvem(ClienteFalso([])), local)
    stt.carregar()
    assert stt.carregado and not local.carregado
    sem_chave = STTComFallback(_nuvem(ClienteFalso([]), chave=None), LocalFalso())
    sem_chave.carregar()
    assert sem_chave.local.carregado  # sem chave do Groq, o PC é o principal


def test_wav_mono_16_bits() -> None:
    with wave.open(io.BytesIO(para_wav(np.full(1600, 2.0, np.float32)))) as arquivo:
        assert (arquivo.getnchannels(), arquivo.getsampwidth(), arquivo.getframerate()) == (
            1,
            2,
            16000,
        )
        amostras = np.frombuffer(arquivo.readframes(1600), np.int16)
    assert amostras.max() == 32767  # acima de 1.0 é cortado, não estoura


def test_vocabulario_entra_na_dica() -> None:
    prompt = montar_prompt("Jarvis", ["DangerMap", "Içara"])
    assert prompt.startswith("Jarvis, abre o YouTube") and prompt.endswith("DangerMap, Içara.")
    assert montar_prompt("Jarvis", []).endswith("Clima em Içara.")


@pytest.mark.parametrize(
    ("motor", "classe"), [("local", TranscritorWhisper), ("groq", STTComFallback)]
)
def test_config_escolhe_o_motor(cfg, motor, classe) -> None:
    from jarvis.core.voice_loop import criar_stt

    cfg.llm.provedores["groq"] = ProvedorCfg(
        base_url="https://api.groq.com/openai/v1", modelo="x", chave_env="GROQ_API_KEY"
    )
    cfg.segredos = Segredos(_env_file=None, groq_api_key="gsk-teste")
    cfg.stt.motor = motor
    assert isinstance(criar_stt(cfg), classe)
