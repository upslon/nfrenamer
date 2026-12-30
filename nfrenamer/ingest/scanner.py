"""Read supported images and PDF pages, using native PDF text when available."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nfrenamer.ocr.rapid import OCRResult, RapidOCREngine

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".pdf"}
MIN_NATIVE_TEXT_LENGTH = 20


@dataclass(frozen=True)
class ScannedDocument:
    path: Path
    page_number: int | None
    text: str
    confidence: float | None
    page_count: int


def discover_files(folder: Path) -> list[Path]:
    """Return supported files recursively, sorted deterministically."""
    return sorted(
        (
            path
            for path in folder.rglob("*")
            if path.is_file() and path.suffix.casefold() in SUPPORTED_EXTENSIONS
        ),
        key=lambda path: str(path).casefold(),
    )


def _ocr_array(engine: RapidOCREngine, image: Any) -> OCRResult:
    return engine.recognize_array(image)


def _scan_pdf(path: Path, engine: RapidOCREngine) -> Iterator[ScannedDocument]:
    import numpy as np
    import pymupdf

    with pymupdf.open(path) as pdf:
        page_count = len(pdf)
        for index, page in enumerate(pdf):
            text = page.get_text("text").strip()
            confidence: float | None = None
            if len(text) < MIN_NATIVE_TEXT_LENGTH:
                pixmap = page.get_pixmap(dpi=250, alpha=False)
                image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                    pixmap.height,
                    pixmap.width,
                    pixmap.n,
                )
                ocr_result = _ocr_array(engine, image)
                text = ocr_result.text
                confidence = ocr_result.confidence
            yield ScannedDocument(path, index + 1, text, confidence, page_count)


def scan_path(path: Path, engine: RapidOCREngine) -> Iterator[ScannedDocument]:
    """Yield one record for each image or PDF page."""
    if path.suffix.casefold() == ".pdf":
        yield from _scan_pdf(path, engine)
        return
    result = engine.recognize_path(path)
    yield ScannedDocument(path, None, result.text, result.confidence, 1)
