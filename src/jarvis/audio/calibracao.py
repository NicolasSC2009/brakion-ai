"""Calibração da wake word com a sua voz: `python -m jarvis --calibrar-wake-word`.

O modelo "hey jarvis" foi treinado em inglês, e a nota que ele dá varia muito
de pessoa para pessoa e de microfone para microfone. A calibração mede:

1. o ambiente (você falando normalmente, sem dizer a frase): a maior nota que
   apareceu sem querer;
2. você dizendo a frase algumas vezes: a nota de cada vez.

O limiar sugerido fica entre as duas, mais perto da sua voz se der folga e
mais perto do ambiente se a sua voz pontuar baixo. Nada é gravado em disco:
o áudio só passa pelo detector, na memória.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

LIMIAR_MINIMO = 0.15
LIMIAR_MAXIMO = 0.85


@dataclass(frozen=True)
class Sugestao:
    limiar: float
    confiavel: bool
    explicacao: str


def sugerir_limiar(picos_voz: list[float], pico_ambiente: float) -> Sugestao:
    """`picos_voz`: a nota de cada vez que você disse a frase; `pico_ambiente`: o maior ruído."""
    if not picos_voz:
        return Sugestao(0.5, False, "Nenhuma tentativa foi medida.")
    acertos = sorted(picos_voz)
    # Ignora a pior tentativa se houver várias (uma fala atropelada não deve
    # derrubar o limiar para todo mundo), mas nunca a ponto de ficar sem dados.
    base = acertos[1] if len(acertos) >= 4 else acertos[0]
    if base <= pico_ambiente + 0.05:
        limiar = min(max(pico_ambiente + 0.05, LIMIAR_MINIMO), LIMIAR_MAXIMO)
        return Sugestao(
            round(limiar, 2),
            False,
            "A sua voz e o ambiente deram notas parecidas: o Jarvis pode não te ouvir ou "
            "acordar sozinho. Tente falar mais perto do microfone, ou use o atalho.",
        )
    # 40% do caminho entre o ambiente e a sua voz: folga para os dois lados.
    limiar = pico_ambiente + 0.4 * (base - pico_ambiente)
    limiar = min(max(limiar, LIMIAR_MINIMO), LIMIAR_MAXIMO)
    detectadas = sum(p >= limiar for p in picos_voz)
    return Sugestao(
        round(limiar, 2),
        True,
        f"Com esse limiar, {detectadas} de {len(picos_voz)} tentativas teriam ativado, "
        f"e o ambiente (no máximo {pico_ambiente:.2f}) não ativaria.",
    )


_LIMIAR_YAML = re.compile(
    r"(?m)^(wake_word:\n(?:[ \t]+.*\n|[ \t]*\n)*?[ \t]+limiar:[ \t]*)([0-9.]+)"
)


def atualizar_limiar_no_yaml(texto: str, limiar: float) -> str:
    """Troca só o número do `wake_word.limiar`, mantendo comentários e o resto do arquivo."""
    novo, trocas = _LIMIAR_YAML.subn(lambda m: f"{m.group(1)}{limiar:.2f}", texto, count=1)
    if trocas == 0:
        raise ValueError("não achei wake_word.limiar no config.yaml")
    return novo


async def _medir(fila, detector, segundos: float) -> float:
    detector.reiniciar()
    maior = 0.0
    fim = asyncio.get_running_loop().time() + segundos
    while asyncio.get_running_loop().time() < fim:
        _, bloco = await fila.get()
        maior = max(maior, detector.alimentar(bloco))
    return maior


async def calibrar(cfg, caminho_config: Path, tentativas: int = 5) -> None:
    from jarvis.audio.capture import Microfone
    from jarvis.audio.devices import resolver_dispositivo
    from jarvis.audio.wakeword import DetectorWakeWord, criar_modelo_openwakeword
    from jarvis.config import PASTA_MODELOS

    frase = cfg.wake_word.frase
    print("Calibração da wake word")
    print("Se o Jarvis da bandeja estiver aberto, aperte Ctrl+Alt+K para ele não ouvir agora.\n")
    modelo = criar_modelo_openwakeword(PASTA_MODELOS / "openwakeword", cfg.wake_word.modelo)
    detector = DetectorWakeWord(modelo, cfg.wake_word.limiar)
    microfone = Microfone(resolver_dispositivo(cfg.audio.microfone, "entrada"))
    microfone.abrir()
    fila = microfone.assinar()
    try:
        await asyncio.to_thread(
            input, f"1) Por 10 segundos, fale normalmente SEM dizer '{frase}'. Enter para começar."
        )
        ambiente = await _medir(fila, detector, 10)
        print(f"   Maior nota do ambiente: {ambiente:.2f}\n")
        picos: list[float] = []
        for i in range(1, tentativas + 1):
            await asyncio.to_thread(input, f"2.{i}) Enter e diga '{frase}' uma vez.")
            pico = await _medir(fila, detector, 3)
            picos.append(pico)
            print(f"   Nota: {pico:.2f} {'#' * int(pico * 40)}")
    finally:
        microfone.fechar()

    sugestao = sugerir_limiar(picos, ambiente)
    print(f"\nLimiar atual: {cfg.wake_word.limiar:.2f}. Sugerido: {sugestao.limiar:.2f}.")
    print(sugestao.explicacao)
    resposta = await asyncio.to_thread(input, "Salvar o sugerido no config.yaml? (s/n) ")
    if resposta.strip().lower() not in ("s", "sim", "y"):
        print("Nada foi alterado.")
        return
    texto = caminho_config.read_text(encoding="utf-8")
    caminho_config.write_text(atualizar_limiar_no_yaml(texto, sugestao.limiar), encoding="utf-8")
    print(f"Salvo. Reinicie o Jarvis da bandeja para usar o limiar {sugestao.limiar:.2f}.")
