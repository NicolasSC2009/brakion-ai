"""Gera brakion.png e brakion.ico a partir do logo.svg.

Rode: uv run python desktop/electron/gerar_icone.py. O nome do arquivo muda junto com a logo,
porque o Windows guarda os ícones dos atalhos em cache pelo caminho.
"""

import os
from io import BytesIO
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

PASTA = Path(__file__).parent
app = QGuiApplication([])
desenho = QSvgRenderer(str(PASTA / "logo.svg"))


def renderizar(lado: int) -> Image.Image:
    imagem = QImage(lado, lado, QImage.Format.Format_ARGB32)
    imagem.fill(0)
    pintor = QPainter(imagem)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    desenho.render(pintor)
    pintor.end()
    memoria = QBuffer()
    memoria.open(QIODevice.OpenModeFlag.WriteOnly)
    imagem.save(memoria, "PNG")
    return Image.open(BytesIO(memoria.data().data())).convert("RGBA")


renderizar(512).save(PASTA / "brakion.png")
tamanhos = [16, 20, 24, 32, 40, 48, 64, 128, 256]
grande, *menores = [renderizar(t) for t in reversed(tamanhos)]
grande.save(PASTA / "brakion.ico", sizes=[(t, t) for t in tamanhos], append_images=menores)
