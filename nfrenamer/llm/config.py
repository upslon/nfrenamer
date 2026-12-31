"""Persistent settings for local language model backends."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def default_model_folders() -> list[str]:
    """Return known model folders that exist on this computer."""
    candidates = [Path(r"E:\AI\LM_STUDIO\MODELS")]
    return [str(path) for path in candidates if path.is_dir()]


class LLMSettings(BaseModel):
    """Settings for the LM Studio OpenAI-compatible local server."""

    model_config = ConfigDict(extra="ignore")

    backend: Literal["lmstudio"] = "lmstudio"
    lmstudio_url: str = "http://localhost:1234/v1"
    model_folders: list[str] = Field(default_factory=default_model_folders)
    model: str = ""
    fallback_model: str = ""
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_image_side: int = Field(default=1600, ge=256, le=4096)
    timeout_s: float = Field(default=60, ge=5, le=1800)
    first_call_timeout_s: float = Field(default=300, ge=5, le=1800)
    min_ocr_confidence: float = Field(default=0.65, ge=0, le=1)


def config_path() -> Path:
    """Return the per-user configuration path."""
    appdata = os.environ.get("APPDATA")
    root = Path(appdata) if appdata else Path.home() / ".config"
    return root / "NFRenamer" / "config.toml"


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def save_settings(settings: LLMSettings, path: Path | None = None) -> Path:
    """Write the supported settings atomically as UTF-8 TOML."""
    destination = path or config_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    model_folders = ", ".join(_quote(folder) for folder in settings.model_folders)
    content = "\n".join(
        [
            "[llm]",
            f"backend = {_quote(settings.backend)}",
            f"lmstudio_url = {_quote(settings.lmstudio_url)}",
            f"model_folders = [{model_folders}]",
            f"model = {_quote(settings.model)}",
            f"fallback_model = {_quote(settings.fallback_model)}",
            f"temperature = {settings.temperature}",
            f"max_image_side = {settings.max_image_side}",
            f"timeout_s = {settings.timeout_s}",
            f"first_call_timeout_s = {settings.first_call_timeout_s}",
            f"min_ocr_confidence = {settings.min_ocr_confidence}",
            "",
        ]
    )
    temporary = destination.with_suffix(f"{destination.suffix}.tmp")
    temporary.write_text(content, encoding="utf-8", newline="\n")
    temporary.replace(destination)
    return destination


def load_settings(path: Path | None = None) -> LLMSettings:
    """Load settings, creating the documented defaults on first use."""
    source = path or config_path()
    if not source.exists():
        settings = LLMSettings()
        save_settings(settings, source)
        return settings
    with source.open("rb") as stream:
        data = tomllib.load(stream)
    return LLMSettings.model_validate(data.get("llm", {}))
