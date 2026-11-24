"""HUD: janelinha sem borda, sempre no topo, semitransparente e arrastável.

Mostra o estado com um anel colorido (que pulsa ouvindo e falando), a
última frase que você disse, a resposta do Jarvis e, num jogo da velha, o
tabuleiro. Não aparece na barra de tarefas.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

# Estado (ou ativação) → (cor do anel, texto)
APARENCIA: dict[str, tuple[str, str]] = {
    "ocioso": ("#5b8def", "Pronto"),
    "ouvindo": ("#3ddc84", "Ouvindo..."),
    "pensando": ("#f5b83d", "Pensando..."),
    "falando": ("#38d6f5", "Falando"),
    "dormindo": ("#8a6fd1", "Descansando"),
    "desligado": ("#e0525a", "Escuta desligada"),
    "carregando": ("#9aa4b2", "Carregando..."),
    "erro": ("#e0525a", "Erro"),
}
LARGURA = 380
TAMANHO_ANEL = 54


class Hud(QWidget):
    def __init__(self, nome: str = "Jarvis") -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,  # Tool: fora da barra de tarefas
        )
        self.setWindowTitle(f"{nome} HUD")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # não rouba o foco
        self.setFixedWidth(LARGURA)
        self.setWindowOpacity(0.97)

        self.chave_estado = "carregando"
        self.nao_perturbe = False
        self._fase = 0.0
        self._arrastando: QPoint | None = None
        self._resposta = ""

        self.rotulo_estado = QLabel()
        self.rotulo_estado.setStyleSheet("color: white; font-weight: 600; font-size: 13px;")
        self.rotulo_usuario = self._rotulo("#aab4c3")
        self.rotulo_resposta = self._rotulo("#e9eef5")
        self.rotulo_jogo = QLabel()
        self.rotulo_jogo.setFont(QFont("Consolas", 10))
        self.rotulo_jogo.setStyleSheet("color: #e9eef5;")
        self.rotulo_jogo.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(TAMANHO_ANEL + 30, 12, 14, 12)
        layout.setSpacing(3)
        for widget in (
            self.rotulo_estado,
            self.rotulo_usuario,
            self.rotulo_resposta,
            self.rotulo_jogo,
        ):
            layout.addWidget(widget)

        self._animacao = QTimer(self)
        self._animacao.timeout.connect(self._animar)
        self._animacao.start(33)
        self._atualizar_estado()
        self._posicionar()

    @staticmethod
    def _rotulo(cor: str) -> QLabel:
        rotulo = QLabel()
        rotulo.setWordWrap(True)
        rotulo.setStyleSheet(f"color: {cor}; font-size: 12px;")
        rotulo.hide()
        return rotulo

    def _posicionar(self) -> None:
        tela = QApplication.primaryScreen()
        if tela is not None:
            area = tela.availableGeometry()
            self.move(area.right() - LARGURA - 20, area.top() + 20)

    # ---------------- eventos do núcleo ----------------

    def ao_evento(self, tipo: str, dados: Any) -> None:
        if tipo == "estado":
            estado, ativacao = dados
            self.chave_estado = ativacao if ativacao != "ativo" else estado
            self._atualizar_estado()
        elif tipo == "usuario":
            self._mostrar(self.rotulo_usuario, f"Você: {dados}")
            self._resposta = ""
        elif tipo == "resposta_inicio":
            self._resposta = ""
        elif tipo == "resposta_parcial":
            self._resposta += str(dados)
            self._mostrar(self.rotulo_resposta, self._resposta.strip())
        elif tipo == "resposta_fim" and dados:
            self._resposta = str(dados)
            self._mostrar(self.rotulo_resposta, self._resposta)
        elif tipo == "status":
            self.rotulo_estado.setToolTip(str(dados))
        elif tipo == "nao_perturbe":
            self.nao_perturbe = bool(dados)
            self._atualizar_estado()
        elif tipo == "jogo":
            if dados:
                self.rotulo_jogo.setText(str(dados))
                self.rotulo_jogo.show()
            else:
                self.rotulo_jogo.hide()
            self.adjustSize()
        elif tipo == "erro":
            self.chave_estado = "erro"
            self._mostrar(self.rotulo_resposta, str(dados))
            self._atualizar_estado()
        elif tipo == "hud_alternar":
            self.setVisible(not self.isVisible())

    def _mostrar(self, rotulo: QLabel, texto: str) -> None:
        # Respostas longas: o HUD mostra o começo; a voz fala tudo.
        if len(texto) > 220:
            texto = texto[:217].rstrip() + "..."
        rotulo.setText(texto)
        rotulo.setVisible(bool(texto))
        self.adjustSize()

    def _atualizar_estado(self) -> None:
        _, texto = APARENCIA.get(self.chave_estado, APARENCIA["ocioso"])
        if self.nao_perturbe:
            texto += "  ·  não perturbe"
        self.rotulo_estado.setText(texto)
        self.update()

    # ---------------- desenho ----------------

    @property
    def cor_anel(self) -> QColor:
        return QColor(APARENCIA.get(self.chave_estado, APARENCIA["ocioso"])[0])

    def _animar(self) -> None:
        if self.chave_estado in ("ouvindo", "falando", "pensando", "carregando"):
            self._fase = (self._fase + 0.12) % (2 * math.pi)
            self.update()

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(QColor(18, 22, 30, 245))
        pintor.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)

        cor = self.cor_anel
        centro_y = 12 + TAMANHO_ANEL / 2
        centro = QRectF(14, centro_y - TAMANHO_ANEL / 2, TAMANHO_ANEL, TAMANHO_ANEL)
        animado = self.chave_estado in ("ouvindo", "falando", "pensando", "carregando")
        pulso = (math.sin(self._fase) + 1) / 2 if animado else 0.0
        # Halo que pulsa
        halo = QColor(cor)
        halo.setAlpha(int(40 + 70 * pulso))
        pintor.setBrush(halo)
        extra = 2 + 5 * pulso
        pintor.drawEllipse(centro.adjusted(-extra, -extra, extra, extra))
        # Anel
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.setPen(QPen(cor, 5))
        pintor.drawEllipse(centro.adjusted(4, 4, -4, -4))
        if self.chave_estado == "pensando":
            # Arco girando
            pintor.setPen(QPen(QColor("white"), 3))
            pintor.drawArc(centro.adjusted(10, 10, -10, -10), int(-self._fase * 57.3 * 16), 90 * 16)
        pintor.end()

    # ---------------- arrastar ----------------

    def mousePressEvent(self, evento: QMouseEvent) -> None:
        if evento.button() == Qt.MouseButton.LeftButton:
            self._arrastando = evento.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, evento: QMouseEvent) -> None:
        if self._arrastando is not None:
            self.move(evento.globalPosition().toPoint() - self._arrastando)

    def mouseReleaseEvent(self, _evento: QMouseEvent) -> None:
        self._arrastando = None
