"""Lazy adapter for RapidOCR so importing the CLI never requires OCR packages."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class OCRResult:
    text: str
    confidence: float | None


class RapidOCREngine:
    """Run the local RapidOCR ONNX Runtime engine on an image."""

    def __init__(self) -> None:
        self._engine: Any | None = None

    def _get_engine(self) -> Any:
        if self._engine is None:
            try:
                rapidocr = import_module("rapidocr")
            except ImportError as exc:
                raise RuntimeError(
                    "OCR não instalado. Instale o extra com: python -m pip install -e '.[ocr]'"
                ) from exc
            self._engine = rapidocr.RapidOCR()
        return self._engine

    def recognize_path(self, path: Path) -> OCRResult:
        result = self._get_engine()(str(path))
        return self._normalize(result)

    def recognize_array(self, image: Any) -> OCRResult:
        result = self._get_engine()(image)
        return self._normalize(result)

    @staticmethod
    def _normalize(result: Any) -> OCRResult:
        texts = getattr(result, "txts", None)
        scores = getattr(result, "scores", None)
        if texts is None and isinstance(result, tuple) and result:
            texts = result[0]
            scores = result[2] if len(result) > 2 else None
        if texts is None:
            return OCRResult("", None)
        line_texts = [str(line).strip() for line in texts if str(line).strip()]
        confidence_values = (
            [float(score) for score in scores if score is not None] if scores is not None else []
        )
        confidence = sum(confidence_values) / len(confidence_values) if confidence_values else None
        return OCRResult("\n".join(line_texts), confidence)
