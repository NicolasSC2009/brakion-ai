"""Ponto de entrada: `python -m jarvis [--texto | --voz] [--benchmark]`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import sys
from pathlib import Path

from jarvis.brain.fabrica import aquecer_ollama, criar_llm, provedor_para_aquecer
from jarvis.brain.modelos import listar_modelos
from jarvis.config import Config, carregar_config
from jarvis.core.assistant import Assistente
from jarvis.logging_setup import configurar_logs
from jarvis.safety.confirm import confirmar_por_texto
from jarvis.skills.registry import REGISTRO, descobrir_skills

log = logging.getLogger("jarvis")

COMANDOS_SAIR = {"sair", "exit", "quit"}


def _ler_argumentos(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="jarvis", description="Assistente pessoal por voz.")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--texto", action="store_true", help="conversa pelo terminal (padrão)")
    modo.add_argument("--voz", action="store_true", help="conversa por voz (a partir da F2)")
    parser.add_argument(
        "--benchmark", action="store_true", help="mostra o tempo de cada etapa após cada resposta"
    )
    parser.add_argument("--config", type=Path, help="caminho de outro config.yaml")
    parser.add_argument("--debug", action="store_true", help="mostra os logs também no terminal")
    parser.add_argument(
        "--listar-modelos",
        action="store_true",
        help="lista os modelos disponíveis em cada provedor e sai",
    )
    return parser.parse_args(argv)


async def modo_texto(cfg: Config, benchmark: bool) -> None:
    llm = criar_llm(cfg)
    assistente = Assistente(cfg, llm, confirmar=confirmar_por_texto)
    nome = cfg.assistente.nome

    aquecimento = None
    if (ollama := provedor_para_aquecer(cfg, llm)) is not None:
        # Em segundo plano: você já pode digitar enquanto o modelo carrega.
        aquecimento = asyncio.create_task(aquecer_ollama(ollama))
        print(f"Carregando o modelo local ({ollama.modelo}) em segundo plano...")

    disponiveis = llm.disponiveis()
    print(f"{nome} no modo texto. Digite 'sair' para encerrar.")
    print(f"Cérebro, em ordem de tentativa: {', '.join(disponiveis) or 'nenhum'}")
    print(f"Habilidades: {', '.join(s.nome for s in REGISTRO.listar())}\n")

    while True:
        try:
            linha = await asyncio.to_thread(input, "Você: ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if linha.strip().lower() in COMANDOS_SAIR:
            break
        if not linha.strip():
            continue
        print(f"{nome}: ", end="", flush=True)
        async for pedaco in assistente.responder(linha):
            print(pedaco, end="", flush=True)
        print()
        if benchmark and assistente.ultimo_cronometro:
            print(f"  [tempos] {assistente.ultimo_cronometro.resumo()}")
        print()
    if aquecimento is not None and not aquecimento.done():
        aquecimento.cancel()
    print(f"Até logo, {cfg.assistente.tratamento}.")


def main(argv: list[str] | None = None) -> int:
    # O console do Windows nem sempre está em UTF-8; sem isso, acentos quebram.
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")

    args = _ler_argumentos(argv)
    cfg = carregar_config(args.config)
    configurar_logs(cfg.log, console=args.debug)

    if args.listar_modelos:
        for nome, modelos in listar_modelos(cfg).items():
            em_uso = cfg.llm.provedores[nome].modelo
            print(f"== {nome} (em uso: {em_uso})")
            print(modelos if isinstance(modelos, str) else "\n".join(f"  {m}" for m in modelos))
        return 0

    descobrir_skills()
    log.info("Jarvis iniciado; skills: %s", [s.nome for s in REGISTRO.listar()])

    if args.voz:
        print("O modo voz chega na fase 2. Abrindo o modo texto.\n")
    # Ctrl+C encerra sem despejar um traceback na tela.
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(modo_texto(cfg, args.benchmark))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
