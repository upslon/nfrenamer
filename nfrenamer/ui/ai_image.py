"""Prepare a local document image for the LM Studio vision request."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter


def encode_document_image(path: Path, page_number: int | None, max_side: int) -> bytes:
    """Render one image or PDF page as a size-limited PNG byte string."""
    if path.suffix.casefold() == ".pdf":
        with pymupdf.open(path) as pdf:
            index = (page_number or 1) - 1
            if not 0 <= index < len(pdf):
                raise ValueError("A página selecionada não existe mais no PDF.")
            pixmap = pdf[index].get_pixmap(dpi=150, alpha=False)
            image = QImage.fromData(pixmap.tobytes("png"))
    else:
        image = QImage(str(path))
    if image.isNull():
        raise ValueError("Não foi possível preparar a imagem para a IA.")
    if max(image.width(), image.height()) > max_side:
        image = image.scaled(
            QSize(max_side, max_side),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise ValueError("Não foi possível criar a imagem temporária para a IA.")
    if not image.save(buffer, "PNG"):  # type: ignore[call-overload]
        raise ValueError("Não foi possível converter a imagem para PNG.")
    return bytes(buffer.data())  # type: ignore[call-overload]


def encode_test_receipt(max_side: int) -> bytes:
    """Create a synthetic receipt image for a local model connectivity check."""
    image = QImage(900, 1200, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(QColor("black"))
    painter.setFont(QFont("Arial", 30, QFont.Weight.Bold))
    painter.drawText(70, 110, "MERCADO DE TESTE")
    painter.setFont(QFont("Arial", 21))
    lines = [
        "DOCUMENTO FICTICIO — SEM VALOR FISCAL",
        "DANFE NFC-e",
        "Data: 10/04/2026 08:26:00",
        "Pagamento: cartão de débito",
        "Valor total: R$ 18,50",
    ]
    for index, line in enumerate(lines, start=1):
        painter.drawText(70, 110 + index * 95, line)
    painter.end()
    if max(image.width(), image.height()) > max_side:
        image = image.scaled(
            QSize(max_side, max_side),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(
        buffer,
        "PNG",  # type: ignore[call-overload]
    ):
        raise ValueError("Não foi possível preparar a imagem de teste.")
    return bytes(buffer.data())  # type: ignore[call-overload]
