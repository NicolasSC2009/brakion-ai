"""Escolha de microfone e alto-falante pelo nome.

Nesta máquina há dispositivos virtuais (VB-Audio Cable, Voicemod), então
escolher "o primeiro microfone" pode pegar o errado. O config aceita parte
do nome; preferimos a API MME do Windows porque ela converte a taxa de
amostragem sozinha (WASAPI exige a taxa nativa do dispositivo, ex.: 48 kHz).
"""

from __future__ import annotations

from typing import Any, Literal

import sounddevice as sd

Tipo = Literal["entrada", "saida"]


class DispositivoNaoEncontrado(Exception):
    pass


def _canais(dispositivo: dict[str, Any], tipo: Tipo) -> int:
    return int(dispositivo["max_input_channels" if tipo == "entrada" else "max_output_channels"])


def escolher_dispositivo(
    nome: str | None,
    tipo: Tipo,
    dispositivos: list[dict[str, Any]],
    apis: list[dict[str, Any]],
) -> int | None:
    """Devolve o índice do dispositivo cujo nome contém `nome` (None = padrão)."""
    if not nome:
        return None
    alvo = nome.casefold()
    candidatos = [
        (i, d)
        for i, d in enumerate(dispositivos)
        if alvo in str(d["name"]).casefold() and _canais(d, tipo) > 0
    ]
    if not candidatos:
        raise DispositivoNaoEncontrado(f"Nenhum dispositivo de {tipo} com '{nome}' no nome.")

    def prioridade(item: tuple[int, dict[str, Any]]) -> int:
        api = str(apis[item[1]["hostapi"]]["name"])
        return 0 if api == "MME" else 1

    return min(candidatos, key=prioridade)[0]


def resolver_dispositivo(nome: str | None, tipo: Tipo) -> int | None:
    return escolher_dispositivo(nome, tipo, list(sd.query_devices()), list(sd.query_hostapis()))


def descrever_dispositivos() -> str:
    """Texto para o `--listar-dispositivos` (só MME, para não repetir cada aparelho 4 vezes)."""
    apis = list(sd.query_hostapis())
    entrada_padrao, saida_padrao = sd.default.device
    linhas = ["Microfones:"]
    saidas = ["Alto-falantes:"]
    for i, d in enumerate(sd.query_devices()):
        if apis[d["hostapi"]]["name"] != "MME":
            continue
        if d["max_input_channels"] > 0:
            marca = " (padrão)" if i == entrada_padrao else ""
            linhas.append(f"  {d['name']}{marca}")
        if d["max_output_channels"] > 0:
            marca = " (padrão)" if i == saida_padrao else ""
            saidas.append(f"  {d['name']}{marca}")
    return "\n".join(
        [*linhas, "", *saidas, "", "Use parte do nome em audio.microfone / audio.alto_falante."]
    )
