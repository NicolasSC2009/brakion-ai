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
    modo.add_argument("--voz", action="store_true", help="conversa por voz (push-to-talk)")
    modo.add_argument(
        "--app", action="store_true", help="bandeja + HUD, sem terminal (uso do dia a dia)"
    )
    parser.add_argument(
        "--iniciar-com-windows", action="store_true", help="cria o atalho na pasta Inicializar"
    )
    parser.add_argument("--nao-iniciar-com-windows", action="store_true", help="remove esse atalho")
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
    parser.add_argument(
        "--listar-dispositivos", action="store_true", help="lista microfones e alto-falantes e sai"
    )
    parser.add_argument(
        "--baixar-modelos",
        action="store_true",
        help="baixa o modelo do Whisper e a voz offline do Piper e sai",
    )
    parser.add_argument(
        "--jogar-dino",
        action="store_true",
        help="o agente joga o Dino do Chrome (offline); F12 para",
    )
    parser.add_argument(
        "--debug-agente", action="store_true", help="mostra a janela com a visão do agente"
    )
    parser.add_argument(
        "--testar-wake-word",
        action="store_true",
        help="mostra ao vivo a nota do 'Hey Jarvis' para calibrar o limiar",
    )
    parser.add_argument(
        "--servidor",
        action="store_true",
        help="servidor local do app Brakion.AI (127.0.0.1, com token); usado pelo app desktop",
    )
    parser.add_argument("--porta", type=int, default=0, help="porta do --servidor (0 = livre)")
    parser.add_argument(
        "--atalho-brakion",
        action="store_true",
        help="cria o atalho Brakion.AI no Menu Iniciar e na Área de Trabalho",
    )
    parser.add_argument(
        "--calibrar-wake-word",
        action="store_true",
        help="mede a sua voz e o ambiente e sugere (e salva) o limiar do 'Hey Jarvis'",
    )
    return parser.parse_args(argv)


def baixar_modelos(cfg: Config) -> None:
    from jarvis.audio.stt import TranscritorWhisper
    from jarvis.audio.tts import baixar_kokoro, baixar_voz_piper
    from jarvis.audio.wakeword import garantir_modelos
    from jarvis.config import PASTA_MODELOS

    print(f"Whisper '{cfg.stt.modelo}' (pode levar alguns minutos na primeira vez)...")
    TranscritorWhisper(cfg.stt, PASTA_MODELOS).carregar()
    print(f"Voz offline do Piper '{cfg.tts.voz_offline}'...")
    baixar_voz_piper(cfg.tts.voz_offline, PASTA_MODELOS)
    if cfg.tts.motor == "kokoro":
        print("Voz do Kokoro (~350 MB)...")
        baixar_kokoro(PASTA_MODELOS)
    print(f"Wake word '{cfg.wake_word.modelo}'...")
    garantir_modelos(PASTA_MODELOS / "openwakeword", cfg.wake_word.modelo)
    print(f"Pronto. Modelos em {PASTA_MODELOS}")


def jogar_dino(debug: bool) -> int:
    """Roda o agente do Dino direto do terminal (você mesmo pediu, então sem confirmação)."""
    import time

    from jarvis.agentes.dino import AgenteDino

    print("O agente vai assumir o teclado na janela do Chrome com o Dino (chrome://dino).")
    print("Para parar a qualquer momento: F12, ou mouse no canto superior esquerdo da tela.")
    for i in (3, 2, 1):
        print(f"  começando em {i}...")
        time.sleep(1)
    try:
        resultado = AgenteDino(debug=debug).executar()
    except RuntimeError as erro:
        print(f"Não consegui jogar: {erro}")
        return 1
    print(f"Fim: {resultado.motivo} depois de {resultado.segundos:.0f} s.")
    return 0


async def modo_voz(cfg: Config, benchmark: bool) -> None:
    from jarvis.core.servicos import criar_servicos
    from jarvis.core.voice_loop import ModoVozIndisponivel, SessaoVoz, criar_componentes

    try:
        servicos = criar_servicos(cfg)
        await SessaoVoz(cfg, criar_componentes(cfg), benchmark, servicos).executar()
    except ModoVozIndisponivel as erro:
        log.error("Modo voz indisponível: %s", erro)
        print(f"\nNão consegui usar o áudio: {erro}")
        print("Abrindo o modo texto.\n")
        await modo_texto(cfg, benchmark)


class ControleTexto:
    """No modo texto: guarda o não perturbe e recusa o ditado (digitaria no terminal)."""

    def __init__(self, nao_perturbe: bool) -> None:
        self.nao_perturbe = nao_perturbe

    def definir_nao_perturbe(self, ativo: bool) -> None:
        self.nao_perturbe = ativo

    def iniciar_ditado(self) -> bool:
        return False


async def modo_texto(cfg: Config, benchmark: bool) -> None:
    from jarvis import winapi
    from jarvis.core.servicos import criar_servicos, frase_do_lembrete

    controle = ControleTexto(cfg.nao_perturbe)

    async def ao_disparar(lembrete, atrasado: bool) -> None:
        frase = frase_do_lembrete(lembrete, atrasado, cfg.assistente.tratamento)
        print(f"\n[Lembrete] {frase}\nVocê: ", end="", flush=True)
        await asyncio.to_thread(winapi.notificar, cfg.assistente.nome, frase)

    servicos = criar_servicos(cfg, ao_disparar)
    llm = criar_llm(cfg)
    assistente = Assistente(
        cfg, llm, confirmar=confirmar_por_texto, servicos=servicos.para_skills(controle)
    )
    agendador = asyncio.create_task(servicos.agendador.executar())

    def agente_terminou(jogo, resultado, erro) -> None:
        from jarvis.agentes.controlador import frase_de_fim

        frase = frase_de_fim(jogo, resultado, erro, cfg.assistente.tratamento)
        print()
        print(f"[Agente] {frase}")

    assistente.ctx.agente.ao_terminar = agente_terminou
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
        if (tabuleiro := assistente.jogos.desenho()) is not None:
            print(f"\n{tabuleiro}\n")
        if benchmark and assistente.ultimo_cronometro:
            print(f"  [tempos] {assistente.ultimo_cronometro.resumo()}")
        print()
    if aquecimento is not None and not aquecimento.done():
        aquecimento.cancel()
    agendador.cancel()
    servicos.banco.fechar()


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
    if args.listar_dispositivos:
        from jarvis.audio.devices import descrever_dispositivos

        print(descrever_dispositivos())
        return 0
    if args.baixar_modelos:
        baixar_modelos(cfg)
        return 0
    if args.jogar_dino:
        return jogar_dino(args.debug_agente)
    if args.iniciar_com_windows or args.nao_iniciar_com_windows:
        from jarvis.core import autostart

        if args.iniciar_com_windows:
            print(f"Atalho criado: {autostart.ativar()}")
        else:
            removido = autostart.desativar()
            print("Atalho removido." if removido else "Não havia atalho.")
        return 0
    if args.app:
        from jarvis.ui.app import executar_app

        return executar_app(cfg)
    if args.atalho_brakion:
        from jarvis.core import autostart

        for pasta in (autostart.pasta_menu_iniciar(), autostart.pasta_area_de_trabalho()):
            print(f"Atalho criado: {autostart.criar_atalho_brakion(pasta)}")
        return 0
    if args.servidor:
        from jarvis.api.servidor import executar_servidor

        return executar_servidor(cfg, args.porta)
    if args.calibrar_wake_word:
        from jarvis.audio.calibracao import calibrar
        from jarvis.config import CONFIG_PADRAO

        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(calibrar(cfg, args.config or CONFIG_PADRAO))
        return 0
    if args.testar_wake_word:
        from jarvis.core.voice_loop import testar_wake_word

        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(testar_wake_word(cfg))
        return 0

    descobrir_skills()
    log.info("Jarvis iniciado; skills: %s", [s.nome for s in REGISTRO.listar()])

    modo = modo_voz if args.voz else modo_texto
    # Ctrl+C encerra sem despejar um traceback na tela.
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(modo(cfg, args.benchmark))
    print(f"Até logo, {cfg.assistente.tratamento}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
