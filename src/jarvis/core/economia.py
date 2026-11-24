"""Modo economia: quando o Jarvis descansa, ele devolve o PC para você (e para os jogos).

Descansando, ele só precisa da wake word (~50 MB, ~10% de UM núcleo). Então:

- solta da memória o Whisper (~330 MB) e a voz Kokoro (~420 MB);
- tira o modelo do Ollama da placa de vídeo (ele ficava até 30 min ocupando ~5 GB
  dos 8 GB da RX 7600 depois de qualquer uso como reserva);
- baixa a prioridade do processo do Jarvis no Windows, para o jogo sempre ganhar a
  disputa pela CPU.

Ao acordar, recarrega o Whisper e a voz em paralelo (~1,5 s) e volta a prioridade.
Cada passo pode falhar sozinho sem derrubar o resto: o pior caso é não economizar.
"""

from __future__ import annotations

import asyncio
import gc
import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)


def _prioridade(baixa: bool) -> None:
    import psutil

    classe = psutil.BELOW_NORMAL_PRIORITY_CLASS if baixa else psutil.NORMAL_PRIORITY_CLASS
    psutil.Process().nice(classe)


async def liberar_ollama(base_url: str, modelo: str) -> bool:
    """Pede ao Ollama para tirar o modelo da VRAM agora (keep_alive 0). True se estava carregado."""
    import httpx

    from jarvis.brain.fabrica import url_api_nativa_ollama

    gerar = url_api_nativa_ollama(base_url)
    raiz = gerar.rsplit("/api/", 1)[0]
    try:
        async with httpx.AsyncClient(timeout=5) as cliente:
            carregados = (await cliente.get(f"{raiz}/api/ps")).json().get("models") or []
            if not any(m.get("name", "").startswith(modelo) for m in carregados):
                return False
            resposta = await cliente.post(gerar, json={"model": modelo, "keep_alive": 0})
            resposta.raise_for_status()
    except (httpx.HTTPError, ValueError):
        return False  # Ollama fechado: não há o que liberar
    log.info("Ollama: %s saiu da VRAM", modelo)
    return True


class ModoEconomia:
    def __init__(
        self,
        stt: Any,
        tts: Any,
        ollama: tuple[str, str] | None = None,  # (base_url, modelo)
        prioridade: Callable[[bool], None] = _prioridade,
    ) -> None:
        self.stt = stt
        self.tts = tts
        self.ollama = ollama
        self._prioridade = prioridade
        self.ativo = False

    async def entrar(self) -> None:
        if self.ativo:
            return
        self.ativo = True
        for nome, passo in (("Whisper", self.stt), ("voz", self.tts)):
            try:
                if hasattr(passo, "descarregar"):
                    await asyncio.to_thread(passo.descarregar)
            except Exception:
                log.exception("Economia: não consegui soltar o %s", nome)
        gc.collect()
        if self.ollama is not None:
            await liberar_ollama(*self.ollama)
        try:
            self._prioridade(True)
        except Exception:
            log.warning("Economia: não consegui baixar a prioridade", exc_info=True)
        log.info("Modo economia ligado")

    async def sair(self) -> None:
        """Volta ao normal; recarrega o Whisper e a voz em paralelo."""
        if not self.ativo:
            return
        self.ativo = False
        try:
            self._prioridade(False)
        except Exception:
            log.warning("Economia: não consegui voltar a prioridade", exc_info=True)
        tarefas = []
        if hasattr(self.stt, "carregar_async"):
            tarefas.append(self.stt.carregar_async())
        if hasattr(self.tts, "sintetizar"):
            tarefas.append(self.tts.sintetizar("Pronto."))  # carrega o Kokoro
        resultados = await asyncio.gather(*tarefas, return_exceptions=True)
        for resultado in resultados:
            if isinstance(resultado, Exception):
                log.warning("Economia: falha ao recarregar (%s)", type(resultado).__name__)
        log.info("Modo economia desligado")
