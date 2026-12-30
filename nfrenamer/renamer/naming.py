"""Windows-safe filename generation and collision handling."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_INVALID_WINDOWS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


def sanitize_component(value: str, max_length: int = 120) -> str:
    """Remove Windows-invalid characters and reserved device names."""
    cleaned = _INVALID_WINDOWS_CHARS.sub("_", value).strip().rstrip(" .")
    if not cleaned:
        cleaned = "documento"
    if cleaned.split(".", maxsplit=1)[0].upper() in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned[:max_length].rstrip(" .") or "documento"


def build_filename(value: datetime, extension: str, suffix: str = "") -> str:
    """Build the default timestamp filename while preserving the original extension."""
    normalized_extension = extension.lower()
    if normalized_extension and not normalized_extension.startswith("."):
        normalized_extension = f".{normalized_extension}"
    stem = value.strftime("%Y%m%d-%H%M")
    if suffix:
        stem = f"{stem}_{sanitize_component(suffix)}"
    return f"{sanitize_component(stem)}{normalized_extension}"


def collision_name(filename: str, number: int) -> str:
    """Insert the numeric collision suffix before the extension."""
    path = Path(filename)
    return f"{path.stem}-{number}{path.suffix}"


def reserve_unique_name(
    directory: Path,
    filename: str,
    reserved_casefolded: set[str],
    source: Path | None = None,
) -> str:
    """Reserve a case-insensitively unique filename in a directory."""
    source_name = source.name.casefold() if source else None
    existing = (
        {item.name.casefold() for item in directory.iterdir()} if directory.exists() else set()
    )
    existing.discard(source_name)
    candidate = filename
    collision_number = 2
    while candidate.casefold() in existing or candidate.casefold() in reserved_casefolded:
        candidate = collision_name(filename, collision_number)
        collision_number += 1
    reserved_casefolded.add(candidate.casefold())
    return candidate
