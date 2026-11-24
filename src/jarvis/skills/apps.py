"""Abrir e fechar aplicativos.

Abrir:
1. mapa `apps.atalhos` do config (nome → comando no PATH ou caminho);
2. senão, a lista do Menu Iniciar do próprio Windows (`Get-StartApps`), que
   inclui apps da Microsoft Store (Spotify, WhatsApp, Calculadora...). A busca
   é aproximada (rapidfuzz), então "abre o vs code" acha "Visual Studio Code".
   Abrimos pelo `shell:AppsFolder\\<AppID>`, o mesmo caminho que o Menu Iniciar usa.

Fechar:
- pede confirmação (pode haver trabalho não salvo);
- usa `taskkill` SEM `/F`: o Windows pede para o app fechar, e ele pode
  perguntar se você quer salvar. Nada é morto à força;
- processos do sistema nunca entram na lista.

Segurança: o LLM só escolhe o NOME. O que é executado vem sempre do config
ou do Menu Iniciar, nunca de um texto livre do LLM.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import Field

from jarvis import winapi
from jarvis.skills.base import Risco, SkillContext, SkillResult, skill
from jarvis.skills.web import normalizar_nome

log = logging.getLogger(__name__)

CACHE_HORAS = 24
_PROCESSOS_PROTEGIDOS = {
    "system",
    "registry",
    "smss",
    "csrss",
    "wininit",
    "winlogon",
    "services",
    "lsass",
    "svchost",
    "dwm",
    "explorer",
    "fontdrvhost",
    "sihost",
    "taskhostw",
    "ctfmon",
    "conhost",
    "runtimebroker",
    "searchhost",
    "startmenuexperiencehost",
    "securityhealthservice",
    "msmpeng",
    "audiodg",
    "python",
    "pythonw",
    "uv",
}


@dataclass(frozen=True)
class AppInstalado:
    nome: str
    app_id: str


class IndiceApps:
    """Lista de apps do Menu Iniciar, com cache em disco (o Get-StartApps leva ~1 s)."""

    def __init__(self, cache: Path | None = None) -> None:
        self.cache = cache
        self._apps: list[AppInstalado] = []
        self._trava = threading.Lock()
        self._carregado = threading.Event()

    def definir(self, apps: list[AppInstalado]) -> None:
        with self._trava:
            self._apps = list(apps)
        self._carregado.set()

    def carregar(self, forcar: bool = False) -> None:
        apps = None if forcar else self._ler_cache()
        if apps is None:
            apps = _listar_menu_iniciar()
            self._gravar_cache(apps)
        self.definir(apps)
        log.info("Índice de apps: %d itens", len(apps))

    def carregar_em_segundo_plano(self) -> None:
        threading.Thread(target=self._carregar_seguro, daemon=True, name="indice-apps").start()

    def _carregar_seguro(self) -> None:
        try:
            self.carregar()
        except Exception:
            log.exception("Não consegui listar os apps do Menu Iniciar")
            self.definir([])

    def apps(self) -> list[AppInstalado]:
        self._carregado.wait(timeout=10)
        with self._trava:
            return list(self._apps)

    def buscar(self, nome: str, minima: int = 80) -> AppInstalado | None:
        from rapidfuzz import fuzz, process

        apps = self.apps()
        if not apps:
            return None
        nomes = [normalizar_nome(a.nome) for a in apps]
        alvo = normalizar_nome(nome)
        # Nome exato ganha sempre (evita "Steam" virar "Steam Support Center").
        for app, normalizado in zip(apps, nomes, strict=True):
            if normalizado == alvo:
                return app
        melhor = process.extractOne(alvo, nomes, scorer=fuzz.WRatio, score_cutoff=minima)
        if melhor is None:
            return None
        return apps[melhor[2]]

    def _ler_cache(self) -> list[AppInstalado] | None:
        if self.cache is None or not self.cache.exists():
            return None
        if time.time() - self.cache.stat().st_mtime > CACHE_HORAS * 3600:
            return None
        try:
            dados = json.loads(self.cache.read_text(encoding="utf-8"))
            apps = [AppInstalado(d["nome"], d["app_id"]) for d in dados]
        except (ValueError, KeyError):
            return None
        return apps or None

    def _gravar_cache(self, apps: list[AppInstalado]) -> None:
        # Lista vazia quase sempre é falha ao listar; não vale guardar por 24 h.
        if self.cache is None or not apps:
            return
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        dados = [{"nome": a.nome, "app_id": a.app_id} for a in apps]
        self.cache.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")


def _listar_menu_iniciar() -> list[AppInstalado]:
    saida = winapi.executar(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
            "Get-StartApps | ConvertTo-Json -Compress",
        ]
    )
    dados = json.loads(saida.stdout or "[]")
    if isinstance(dados, dict):
        dados = [dados]
    return filtrar_apps([(d.get("Name", ""), d.get("AppID", "")) for d in dados])


def filtrar_apps(itens: list[tuple[str, str]]) -> list[AppInstalado]:
    """Tira links da web do Menu Iniciar (ex.: 'Discord' que abre um site)."""
    vistos: set[str] = set()
    apps: list[AppInstalado] = []
    for nome, app_id in itens:
        if not nome or not app_id or app_id.lower().startswith(("http://", "https://")):
            continue
        chave = normalizar_nome(nome)
        if chave in vistos:
            continue
        vistos.add(chave)
        apps.append(AppInstalado(nome, app_id))
    return apps


def _abrir_comando(alvo: str) -> None:
    caminho = Path(os.path.expandvars(alvo))
    if caminho.exists():
        os.startfile(caminho)  # type: ignore[attr-defined]
        return
    executavel = shutil.which(alvo)
    if executavel is None:
        raise FileNotFoundError(alvo)
    subprocess.Popen(
        [executavel],
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
    )


def _abrir_app_instalado(app: AppInstalado) -> None:
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app.app_id}"])


NomeApp = Annotated[
    str, Field(description="Nome do aplicativo, como o usuário falou.", min_length=1, max_length=80)
]


@skill("abrir_app")
def abrir_app(ctx: SkillContext, nome: NomeApp) -> SkillResult:
    """Abre um aplicativo instalado no computador (ex.: Spotify, VS Code, Calculadora)."""
    chave = normalizar_nome(nome)
    for apelido, alvo in ctx.config.apps.atalhos.items():
        if normalizar_nome(apelido) == chave:
            try:
                _abrir_comando(alvo)
            except (OSError, FileNotFoundError):
                return SkillResult(False, f"Não encontrei o programa configurado para {nome}.")
            return SkillResult(True, f"{nome} aberto")

    if ctx.apps is None:
        return SkillResult(False, "A lista de aplicativos não está disponível.")
    app = ctx.apps.buscar(nome, ctx.config.apps.similaridade_minima)
    if app is None:
        return SkillResult(False, f"Não encontrei nenhum aplicativo chamado {nome}.")
    _abrir_app_instalado(app)
    return SkillResult(True, f"{app.nome} aberto", {"app": app.nome})


def encontrar_processo(nome: str, processos_cfg: dict[str, str], rodando: list[str]) -> str | None:
    """Escolhe qual processo fechar a partir do nome falado. Separado para testar."""
    from rapidfuzz import fuzz, process

    chave = normalizar_nome(nome)
    por_nome = {normalizar_nome(p).removesuffix(".exe"): p for p in rodando}
    permitidos = {k: v for k, v in por_nome.items() if k not in _PROCESSOS_PROTEGIDOS}

    for apelido, processo_cfg in processos_cfg.items():
        if normalizar_nome(apelido) == chave:
            alvo = normalizar_nome(processo_cfg).removesuffix(".exe")
            return permitidos.get(alvo)
    if chave in permitidos:
        return permitidos[chave]
    melhor = process.extractOne(chave, list(permitidos), scorer=fuzz.WRatio, score_cutoff=88)
    return permitidos[melhor[0]] if melhor else None


@skill(
    "fechar_app",
    risco=Risco.MEDIO,
    requer_confirmacao=True,
    pergunta_confirmacao="Fechar {nome}? Se houver algo não salvo, o programa vai perguntar.",
)
def fechar_app(ctx: SkillContext, nome: NomeApp) -> SkillResult:
    """Fecha um aplicativo aberto (pede para ele fechar normalmente, sem forçar)."""
    import psutil

    rodando = sorted({p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"]})
    processo = encontrar_processo(nome, ctx.config.apps.processos, rodando)
    if processo is None:
        # Apps da Microsoft Store (Calculadora, Fotos...) rodam dentro de outro processo:
        # aí fecha pela janela, como clicar no X.
        from jarvis.pc.janelas import buscar_janela, janelas_abertas

        janela = buscar_janela(nome, janelas_abertas())
        if janela is None or janela.processo in {"python.exe", "pythonw.exe"}:
            return SkillResult(False, f"{nome} não parece estar aberto.")
        winapi.fechar_hwnd(janela.hwnd)
        return SkillResult(True, f"{janela.nome} fechado", {"janela": janela.titulo})
    resultado = winapi.executar(["taskkill", "/IM", processo])
    if resultado.returncode != 0:
        return SkillResult(False, f"Pedi para fechar {nome}, mas ele não fechou.")
    return SkillResult(True, f"{nome} fechado", {"processo": processo})
