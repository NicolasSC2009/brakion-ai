"""Ícone na bandeja do Windows, com o menu de controle do Jarvis."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from jarvis.ui.hud import APARENCIA


@dataclass
class AcoesBandeja:
    """O que cada item do menu faz (injetado pelo app; nos testes, funções falsas)."""

    alternar_ativacao: Callable[[], None]
    definir_nao_perturbe: Callable[[bool], None]
    mostrar_hud: Callable[[bool], None]
    abrir_logs: Callable[[], None]
    abrir_config: Callable[[], None]
    iniciar_com_windows: Callable[[bool], None]
    inicia_com_windows: Callable[[], bool]
    sair: Callable[[], None]


def desenhar_icone(cor: str = "#5b8def", letra: str = "J") -> QIcon:
    """Ícone próprio, desenhado em código: um círculo com a inicial do assistente."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(pixmap)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setPen(Qt.PenStyle.NoPen)
    pintor.setBrush(QColor(cor))
    pintor.drawEllipse(2, 2, 60, 60)
    pintor.setPen(QColor("white"))
    fonte = QFont("Segoe UI", 30)
    fonte.setBold(True)
    pintor.setFont(fonte)
    pintor.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, letra)
    pintor.end()
    return QIcon(pixmap)


class Bandeja(QSystemTrayIcon):
    def __init__(self, acoes: AcoesBandeja, nome: str = "Jarvis") -> None:
        super().__init__(desenhar_icone(letra=nome[:1].upper() or "J"))
        self.acoes = acoes
        self.nome = nome
        self.ativacao = "ativo"
        self.setToolTip(f"{nome}: carregando...")

        menu = QMenu()
        self.acao_ativacao = QAction("Pausar escuta (descansar)", menu)
        self.acao_ativacao.triggered.connect(acoes.alternar_ativacao)
        self.acao_nao_perturbe = QAction("Não perturbe", menu, checkable=True)
        self.acao_nao_perturbe.toggled.connect(acoes.definir_nao_perturbe)
        self.acao_hud = QAction("Mostrar HUD", menu, checkable=True, checked=True)
        self.acao_hud.toggled.connect(acoes.mostrar_hud)
        self.acao_logs = QAction("Abrir logs", menu)
        self.acao_logs.triggered.connect(acoes.abrir_logs)
        self.acao_config = QAction("Abrir configuração", menu)
        self.acao_config.triggered.connect(acoes.abrir_config)
        self.acao_windows = QAction(
            "Iniciar com o Windows", menu, checkable=True, checked=acoes.inicia_com_windows()
        )
        self.acao_windows.toggled.connect(acoes.iniciar_com_windows)
        self.acao_sair = QAction("Sair", menu)
        self.acao_sair.triggered.connect(acoes.sair)

        for acao in (self.acao_ativacao, self.acao_nao_perturbe, self.acao_hud):
            menu.addAction(acao)
        menu.addSeparator()
        for acao in (self.acao_logs, self.acao_config, self.acao_windows):
            menu.addAction(acao)
        menu.addSeparator()
        menu.addAction(self.acao_sair)
        self._menu = menu  # mantém a referência viva
        self.setContextMenu(menu)
        # Clique simples no ícone: mostra/esconde o HUD.
        self.activated.connect(self._ao_clicar)

    def _ao_clicar(self, motivo: QSystemTrayIcon.ActivationReason) -> None:
        if motivo == QSystemTrayIcon.ActivationReason.Trigger:
            self.acao_hud.toggle()

    def ao_evento(self, tipo: str, dados: Any) -> None:
        if tipo == "estado":
            estado, ativacao = dados
            self.ativacao = ativacao
            chave = ativacao if ativacao != "ativo" else estado
            cor, texto = APARENCIA.get(chave, APARENCIA["ocioso"])
            self.setIcon(desenhar_icone(cor, self.nome[:1].upper() or "J"))
            self.setToolTip(f"{self.nome}: {texto}")
            self.acao_ativacao.setText(
                "Pausar escuta (descansar)" if ativacao == "ativo" else "Reativar escuta"
            )
        elif tipo == "nao_perturbe":
            # Atualiza a marca sem disparar a ação de novo (evita laço).
            self.acao_nao_perturbe.blockSignals(True)
            self.acao_nao_perturbe.setChecked(bool(dados))
            self.acao_nao_perturbe.blockSignals(False)
        elif tipo == "hud_alternar":
            self.acao_hud.blockSignals(True)
            self.acao_hud.setChecked(not self.acao_hud.isChecked())
            self.acao_hud.blockSignals(False)
        elif tipo == "erro":
            self.showMessage(self.nome, str(dados), QSystemTrayIcon.MessageIcon.Warning)
