"""Captura de tela e descrição da tela por um modelo com visão.

`descrever_tela` só roda quando você pede E confirma: a imagem da tela vai
para a API do provedor de visão (Google, por padrão). Nunca é automático.
"""

from __future__ import annotations

import base64
import io
import logging
from pathlib import Path
from typing import Annotated

from pydantic import Field

from jarvis.skills.base import Risco, SkillContext, SkillResult, skill

log = logging.getLogger(__name__)

LARGURA_MAXIMA_VISAO = 1280


def pasta_capturas() -> Path:
    return Path.home() / "Pictures" / "Brakion"


def capturar_imagem():  # -> PIL.Image.Image
    import mss
    from PIL import Image

    with mss.mss() as tela:
        monitor = tela.monitors[1]  # monitor principal
        bruto = tela.grab(monitor)
        return Image.frombytes("RGB", bruto.size, bruto.bgra, "raw", "BGRX")


@skill("capturar_tela")
def capturar_tela(ctx: SkillContext) -> SkillResult:
    """Tira um print da tela principal e salva em Imagens/Brakion."""
    imagem = capturar_imagem()
    pasta = pasta_capturas()
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"captura_{ctx.agora():%Y%m%d_%H%M%S}.png"
    imagem.save(arquivo)
    return SkillResult(True, "Captura salva na pasta Imagens, Brakion", {"arquivo": str(arquivo)})


def imagem_para_data_uri(imagem) -> str:
    """Reduz para no máximo 1280 px de largura e codifica em JPEG (menos dados enviados)."""
    copia = imagem.copy()
    copia.thumbnail((LARGURA_MAXIMA_VISAO, LARGURA_MAXIMA_VISAO))
    buffer = io.BytesIO()
    copia.convert("RGB").save(buffer, format="JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def _instrucao_visao(pergunta: str | None) -> str:
    if not pergunta:
        return (
            "Descreva em português do Brasil, em no máximo três frases curtas e sem markdown, "
            "o que aparece nesta captura de tela."
        )
    return (
        "Responda em português do Brasil, sem markdown, olhando esta captura de tela. Se for um "
        "erro de programação, diga qual é o erro, a causa provável e como corrigir, em até cinco "
        f"frases curtas. Pergunta do usuário: {pergunta}"
    )


@skill(
    "descrever_tela",
    risco=Risco.MEDIO,
    requer_confirmacao=True,
    pergunta_confirmacao="Vou enviar uma imagem da sua tela para a API analisar. Confirma?",
)
async def descrever_tela(
    ctx: SkillContext,
    pergunta: Annotated[
        str | None,
        Field(
            description="O que o usuário quer saber da tela (ex.: qual é o erro). Omita para "
            "uma descrição geral.",
            max_length=300,
        ),
    ] = None,
) -> SkillResult:
    """Descreve a tela ou responde uma pergunta sobre ela, como um erro (envia uma imagem à API)."""
    from openai import AsyncOpenAI, OpenAIError

    cfg = ctx.config
    provedor = cfg.llm.provedores.get(cfg.visao.provedor)
    chave = cfg.segredos.chave(provedor.chave_env) if provedor else None
    if provedor is None or (provedor.chave_env and not chave):
        return SkillResult(False, "A descrição de tela precisa de uma chave do provedor de visão.")
    uri = imagem_para_data_uri(capturar_imagem())
    cliente = AsyncOpenAI(base_url=provedor.base_url, api_key=chave or "sem-chave", timeout=40)
    try:
        resposta = await cliente.chat.completions.create(
            model=cfg.visao.modelo,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": _instrucao_visao(pergunta),
                        },
                        {"type": "image_url", "image_url": {"url": uri}},
                    ],
                }
            ],
        )
    except OpenAIError as erro:
        log.warning("Descrição de tela falhou: %s", type(erro).__name__)
        return SkillResult(False, "Não consegui analisar a tela agora.")
    texto = (resposta.choices[0].message.content or "").strip()
    return SkillResult(bool(texto), texto or "O modelo não descreveu a tela.")
