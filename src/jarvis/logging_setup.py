"""Configuração de logs com rotação em `logs/jarvis.log`."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from jarvis.config import RAIZ_PROJETO, LogCfg

FORMATO = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configurar_logs(cfg: LogCfg, console: bool = False) -> None:
    """Liga o log em arquivo e, opcionalmente, no console.

    No modo texto o console fica desligado por padrão para não misturar
    mensagens de log com a conversa.
    """
    pasta = RAIZ_PROJETO / cfg.pasta
    pasta.mkdir(parents=True, exist_ok=True)

    raiz = logging.getLogger("jarvis")
    raiz.setLevel(cfg.nivel.upper())
    raiz.handlers.clear()

    arquivo = RotatingFileHandler(
        pasta / "jarvis.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    arquivo.setFormatter(logging.Formatter(FORMATO))
    raiz.addHandler(arquivo)

    if console:
        tela = logging.StreamHandler()
        tela.setFormatter(logging.Formatter(FORMATO))
        raiz.addHandler(tela)

    # Bibliotecas HTTP são muito verbosas em INFO; só interessam avisos e erros.
    for nome in ("httpx", "httpcore", "openai"):
        logging.getLogger(nome).setLevel(logging.WARNING)
