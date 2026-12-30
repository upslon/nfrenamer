"""Apply rename batches without overwriting and record enough data to undo them."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RenameOperation:
    source: Path
    target: Path


def app_data_directory() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "NFRenamer"
    return Path.home() / ".config" / "NFRenamer"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        Path(temp_name).replace(path)
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise


def apply_renames(
    operations: list[RenameOperation], undo_directory: Path | None = None
) -> tuple[Path, list[str]]:
    """Apply planned moves, saving an undo manifest before the first move."""
    log_directory = undo_directory or app_data_directory() / "undo"
    log_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = log_directory / f"{timestamp}.json"
    entries: list[dict[str, Any]] = [
        {
            "old_name": str(operation.source),
            "new_name": str(operation.target),
            "sha256": sha256_file(operation.source),
            "applied": False,
        }
        for operation in operations
    ]
    manifest: dict[str, Any] = {"created_at": timestamp, "entries": entries}
    _write_json_atomic(log_path, manifest)
    errors: list[str] = []

    for entry in entries:
        source = Path(entry["old_name"])
        target = Path(entry["new_name"])
        try:
            if not source.exists():
                raise FileNotFoundError("arquivo de origem não encontrado")
            if target.exists():
                raise FileExistsError("o destino já existe; nenhum arquivo foi sobrescrito")
            source.rename(target)
            entry["applied"] = True
            _write_json_atomic(log_path, manifest)
        except OSError as exc:
            errors.append(f"{source}: {exc}")
    return log_path, errors


def latest_undo_log(undo_directory: Path | None = None) -> Path | None:
    directory = undo_directory or app_data_directory() / "undo"
    if not directory.exists():
        return None
    logs = sorted(directory.glob("*.json"))
    return logs[-1] if logs else None


def undo_last_batch(undo_directory: Path | None = None) -> tuple[Path | None, list[str], int]:
    """Restore files from the latest manifest, refusing occupied destinations."""
    log_path = latest_undo_log(undo_directory)
    if log_path is None:
        return None, ["Nenhum lote para desfazer foi encontrado."], 0
    loaded_manifest = json.loads(log_path.read_text(encoding="utf-8"))
    if not isinstance(loaded_manifest, dict):
        return log_path, [f"Log de desfazer inválido: {log_path}"], 0
    manifest: dict[str, Any] = loaded_manifest
    errors: list[str] = []
    restored = 0
    entries = manifest.get("entries", [])
    if not isinstance(entries, list):
        return log_path, [f"Log de desfazer inválido: {log_path}"], 0
    for raw_entry in reversed(entries):
        if not isinstance(raw_entry, dict):
            errors.append(f"Entrada inválida no log: {log_path}")
            continue
        entry: dict[str, Any] = raw_entry
        old_name = entry.get("old_name")
        new_name = entry.get("new_name")
        if not isinstance(old_name, str) or not isinstance(new_name, str):
            errors.append(f"Caminhos inválidos no log: {log_path}")
            continue
        old_path = Path(old_name)
        new_path = Path(new_name)
        expected_hash = str(entry["sha256"])
        try:
            if old_path.exists():
                if sha256_file(old_path) == expected_hash:
                    entry["applied"] = False
                    continue
                raise FileExistsError(f"destino original já existe com outro conteúdo: {old_path}")
            if not new_path.exists():
                if not entry.get("applied", False):
                    continue
                raise FileNotFoundError(f"arquivo renomeado não encontrado: {new_path}")
            if sha256_file(new_path) != expected_hash:
                raise OSError(f"o hash do arquivo renomeado não confere: {new_path}")
            new_path.rename(old_path)
            entry["applied"] = False
            restored += 1
        except OSError as exc:
            errors.append(str(exc))
    _write_json_atomic(log_path, manifest)
    return log_path, errors, restored
