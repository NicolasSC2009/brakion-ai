"""Iniciar com o Windows: um atalho na pasta Inicializar do usuário.

O atalho abre `pythonw.exe -m jarvis --app` (pythonw = sem janela de console).
Desfazer é só apagar o atalho, o que o menu da bandeja e o
`--nao-iniciar-com-windows` fazem. Nada é escrito no registro do Windows.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from jarvis.config import RAIZ_PROJETO

NOME_ATALHO = "Brakion (voz).lnk"
# Nome de antes da troca: ainda conta como ligado e sai junto ao desligar.
NOMES_ANTIGOS = ("Jarvis.lnk",)


def pasta_inicializar() -> Path:
    return (
        Path(os.environ["APPDATA"])
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "Startup"
    )


def caminho_atalho(pasta: Path | None = None) -> Path:
    return (pasta or pasta_inicializar()) / NOME_ATALHO


def _antigos(pasta: Path | None) -> list[Path]:
    return [(pasta or pasta_inicializar()) / nome for nome in NOMES_ANTIGOS]


def esta_ativo(pasta: Path | None = None) -> bool:
    return caminho_atalho(pasta).exists() or any(p.exists() for p in _antigos(pasta))


def pythonw() -> Path:
    """O pythonw.exe do mesmo ambiente (venv) que está rodando o Jarvis."""
    candidato = Path(sys.executable).with_name("pythonw.exe")
    return candidato if candidato.exists() else Path(sys.executable)


def ativar(pasta: Path | None = None, executavel: Path | None = None) -> Path:
    """Cria (ou atualiza) o atalho. Usa o WScript.Shell via COM (comtypes)."""
    import comtypes.client

    destino = caminho_atalho(pasta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    atalho = shell.CreateShortcut(str(destino))
    atalho.TargetPath = str(executavel or pythonw())
    atalho.Arguments = "-m jarvis --app"
    atalho.WorkingDirectory = str(RAIZ_PROJETO)
    atalho.Description = "Brakion: assistente pessoal por voz"
    icone = RAIZ_PROJETO / "desktop" / "electron" / "brakion.ico"
    if icone.exists():
        atalho.IconLocation = str(icone)
    atalho.Save()
    for antigo in _antigos(pasta):
        antigo.unlink(missing_ok=True)
    return destino


def desativar(pasta: Path | None = None) -> bool:
    removido = False
    for alvo in (caminho_atalho(pasta), *_antigos(pasta)):
        if alvo.exists():
            alvo.unlink()
            removido = True
    return removido


# ----------------------------------------- Brakion.AI no Menu Iniciar e na Área de Trabalho


def pasta_menu_iniciar() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def pasta_area_de_trabalho() -> Path:
    # O Windows sabe onde ela está (pode ter sido movida para o OneDrive).
    import comtypes.client

    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    return Path(shell.SpecialFolders("Desktop"))


def criar_atalho_brakion(pasta: Path | None = None) -> Path:
    """Atalho "Brakion.AI" (por padrão, no Menu Iniciar) que abre o app desktop (Electron).

    Enquanto não existe instalador (fase 10), o app roda direto da pasta `desktop/`:
    o Electron sobe o cérebro sozinho. Desfazer: apagar o atalho.
    """
    import comtypes.client

    eletron = RAIZ_PROJETO / "desktop" / "node_modules" / "electron" / "dist" / "electron.exe"
    if not eletron.exists():
        raise FileNotFoundError("Electron não instalado: rode `npm install` em desktop/")
    if not (RAIZ_PROJETO / "desktop" / "dist" / "index.html").exists():
        raise FileNotFoundError("Interface não compilada: rode `npm run build` em desktop/")
    destino = (pasta or pasta_menu_iniciar()) / "Brakion.AI.lnk"
    destino.parent.mkdir(parents=True, exist_ok=True)
    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    atalho = shell.CreateShortcut(str(destino))
    atalho.TargetPath = str(eletron)
    atalho.Arguments = f'"{RAIZ_PROJETO / "desktop"}"'
    atalho.WorkingDirectory = str(RAIZ_PROJETO / "desktop")
    atalho.Description = "Brakion.AI: sua IA pessoal"
    icone = RAIZ_PROJETO / "desktop" / "electron" / "brakion.ico"
    if icone.exists():
        atalho.IconLocation = str(icone)
    atalho.Save()
    return destino
