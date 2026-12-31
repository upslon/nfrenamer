"""Read-only discovery of local GGUF, Ollama, and Hugging Face models."""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

VRAM_LIMIT_BYTES = 16 * 1024**3
VRAM_MARGIN = 1.25
_QUANTIZATION = re.compile(
    r"(?<![A-Z0-9])(?:IQ[1-8]_[A-Z0-9_]+|Q[1-8]_[A-Z0-9_]+|BF16|F16|F32)(?![A-Z0-9])",
    re.IGNORECASE,
)
_OLLAMA_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$", re.IGNORECASE)
_MANIFEST_DIRECTORIES = {"manifests", "manifests-v2"}

ProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True)
class ModelEntry:
    """A read-only description of one locally available model."""

    name: str
    format: str
    size_bytes: int
    quantization: str | None
    supports_vision: bool | None
    estimated_vram_bytes: int
    fits_vram: bool
    source_folder: str
    source_path: str
    compatible_backend: str
    compatible_with_active_backend: bool | None
    loaded_in_active_backend: bool | None = None

    @property
    def size_gib(self) -> float:
        return self.size_bytes / 1024**3

    @property
    def estimated_vram_gib(self) -> float:
        return self.estimated_vram_bytes / 1024**3


@dataclass(frozen=True)
class ModelInventory:
    """Discovered models plus non-fatal scan warnings."""

    entries: tuple[ModelEntry, ...]
    warnings: tuple[str, ...]


def suggested_model_folders() -> list[str]:
    """Return existing LM Studio, Ollama, and Hugging Face model directories."""
    userprofile = Path(os.environ.get("USERPROFILE", str(Path.home())))
    ollama_override = os.environ.get("OLLAMA_MODELS")
    candidates = [
        Path(r"E:\AI\LM_STUDIO\MODELS"),
        userprofile / ".lmstudio" / "models",
        userprofile / ".cache" / "lm-studio" / "models",
        Path(ollama_override) if ollama_override else userprofile / ".ollama" / "models",
        userprofile / ".cache" / "huggingface" / "hub",
    ]
    found: list[str] = []
    seen: set[str] = set()
    for folder in candidates:
        try:
            if not folder.is_dir():
                continue
            canonical = str(folder.resolve()).casefold()
        except OSError:
            continue
        if canonical not in seen:
            found.append(str(folder))
            seen.add(canonical)
    return found


def scan_model_folders(
    folders: list[str],
    selected_backend: str = "lmstudio",
    progress: ProgressCallback | None = None,
) -> ModelInventory:
    """Scan configured directories without changing model files."""
    entries: list[ModelEntry] = []
    warnings: list[str] = []
    seen_entries: set[tuple[str, str]] = set()

    for root_text in folders:
        root = Path(root_text).expanduser()
        if not root.is_dir():
            warnings.append(f"Pasta não encontrada ou sem acesso: {root}")
            continue
        candidates = _candidate_files(root, warnings)
        total = len(candidates)
        if progress:
            progress(0, total, str(root))
        gguf_files = [path for path in candidates if path.suffix.casefold() == ".gguf"]
        gguf_groups: dict[tuple[str, ...], list[Path]] = defaultdict(list)
        for path in gguf_files:
            gguf_groups[_gguf_group(root, path)].append(path)

        for current, path in enumerate(candidates, start=1):
            try:
                if _is_manifest_file(root, path):
                    entry = _read_ollama_manifest(root, path, selected_backend)
                    if entry:
                        _append_unique(entries, seen_entries, entry)
                elif path.suffix.casefold() == ".gguf" and not _is_mmproj(path):
                    entry = _gguf_entry(
                        root, path, gguf_groups[_gguf_group(root, path)], selected_backend
                    )
                    if entry:
                        _append_unique(entries, seen_entries, entry)
                elif path.name.casefold() == "config.json":
                    entry = _hugging_face_entry(root, path, candidates, selected_backend)
                    if entry:
                        _append_unique(entries, seen_entries, entry)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                warnings.append(f"Não foi possível analisar {path}: {exc}")
            if progress:
                progress(current, total, str(path))

    entries.sort(
        key=lambda item: (item.name.casefold(), item.format.casefold(), item.quantization or "")
    )
    return ModelInventory(tuple(entries), tuple(warnings))


def mark_loaded_models(
    inventory: ModelInventory,
    loaded_model_ids: list[str] | None,
) -> ModelInventory:
    """Cross-reference scanned models with identifiers returned by the active server."""
    if loaded_model_ids is None:
        return inventory
    normalized = [item.casefold().replace("\\", "/").rstrip("/") for item in loaded_model_ids]
    updated: list[ModelEntry] = []
    for entry in inventory.entries:
        name = entry.name.casefold().replace("\\", "/").rstrip("/")
        loaded = any(
            identifier == name or identifier.endswith(f"/{name}") for identifier in normalized
        )
        updated.append(replace(entry, loaded_in_active_backend=loaded))
    return ModelInventory(tuple(updated), inventory.warnings)


def _candidate_files(root: Path, warnings: list[str]) -> list[Path]:
    candidates: list[Path] = []

    def on_error(error: OSError) -> None:
        warnings.append(f"Falha ao ler pasta de modelos: {error}")

    for current, directories, files in os.walk(root, onerror=on_error, followlinks=False):
        directories[:] = [name for name in directories if name.casefold() not in {".git", "blobs"}]
        current_path = Path(current)
        for filename in files:
            path = current_path / filename
            try:
                relative = path.relative_to(root)
            except ValueError:
                continue
            is_manifest = bool(
                relative.parts and relative.parts[0].casefold() in _MANIFEST_DIRECTORIES
            )
            if (
                (is_manifest and not filename.casefold().endswith(".meta"))
                or path.suffix.casefold() in {".gguf", ".safetensors"}
                or filename.casefold() == "config.json"
            ):
                candidates.append(path)
    return sorted(candidates, key=lambda item: str(item).casefold())


def _is_manifest_file(root: Path, path: Path) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False
    return bool(relative.parts and relative.parts[0].casefold() in _MANIFEST_DIRECTORIES)


def _is_mmproj(path: Path) -> bool:
    return "mmproj" in path.stem.casefold()


def _gguf_group(root: Path, path: Path) -> tuple[str, ...]:
    relative = path.relative_to(root)
    parts = relative.parts
    if len(parts) >= 3:
        return tuple(part.casefold() for part in parts[:2])
    if len(parts) == 2:
        return (parts[0].casefold(),)
    return ()


def _gguf_entry(
    root: Path,
    path: Path,
    group_files: list[Path],
    selected_backend: str,
) -> ModelEntry | None:
    size = _file_size(path)
    if size <= 0:
        return None
    projectors = [item for item in group_files if _is_mmproj(item)]
    vision_size = sum(_file_size(item) for item in projectors)
    relative = path.relative_to(root)
    if len(relative.parts) >= 3:
        name = f"{relative.parts[0]}/{relative.parts[1]}"
    else:
        name = path.stem
    return _entry(
        name=name,
        model_format="GGUF",
        size_bytes=size + vision_size,
        quantization=_quantization_from_text(path.stem),
        supports_vision=bool(projectors),
        source_folder=str(path.parent),
        source_path=str(path),
        compatible_backend="LM Studio / llama.cpp",
        selected_backend=selected_backend,
        compatible=selected_backend in {"lmstudio", "llama.cpp"},
    )


def _read_ollama_manifest(
    root: Path,
    manifest_path: Path,
    selected_backend: str,
) -> ModelEntry | None:
    manifest = _read_json(manifest_path)
    layers = manifest.get("layers", [])
    if not isinstance(layers, list):
        return None
    model_layers = [
        layer
        for layer in layers
        if isinstance(layer, dict)
        and layer.get("mediaType") == "application/vnd.ollama.image.model"
    ]
    if not model_layers:
        model_layers = [layer for layer in layers if isinstance(layer, dict)]
    if not model_layers:
        return None
    model_layer = max(model_layers, key=lambda layer: int(layer.get("size", 0) or 0))
    model_digest = model_layer.get("digest")
    model_blob = _ollama_blob(root, model_digest)
    if model_blob is None or not model_blob.is_file():
        return None

    blob_sizes: dict[Path, int] = {}
    config = manifest.get("config")
    blob_layers = [config, *layers] if isinstance(config, dict) else layers
    for layer in blob_layers:
        if not isinstance(layer, dict):
            continue
        blob = _ollama_blob(root, layer.get("digest"))
        if blob is not None and blob.is_file():
            blob_sizes[blob] = _file_size(blob)
    size = sum(blob_sizes.values())
    if size <= 0:
        return None
    relative = manifest_path.relative_to(root)
    marker_index = next(
        (
            index
            for index, part in enumerate(relative.parts)
            if part.casefold() in _MANIFEST_DIRECTORIES
        ),
        None,
    )
    name = (
        _ollama_name(relative.parts[marker_index + 1 :])
        if marker_index is not None
        else manifest_path.name
    )
    projector = any(
        isinstance(layer, dict)
        and layer.get("mediaType") == "application/vnd.ollama.image.projector"
        for layer in layers
    )
    return _entry(
        name=name,
        model_format="Ollama",
        size_bytes=size,
        quantization=None,
        supports_vision=True if projector else None,
        source_folder=str(manifest_path.parent),
        source_path=str(manifest_path),
        compatible_backend="Ollama API",
        selected_backend=selected_backend,
        compatible=selected_backend == "ollama",
    )


def _ollama_blob(root: Path, digest: object) -> Path | None:
    if not isinstance(digest, str) or not _OLLAMA_DIGEST.fullmatch(digest):
        return None
    return root / "blobs" / digest.replace(":", "-")


def _ollama_name(parts: tuple[str, ...]) -> str:
    if len(parts) < 4:
        return "/".join(parts)
    host, namespace, model, tag = parts[:4]
    name = f"{model}:{tag}"
    if namespace.casefold() != "library":
        name = f"{namespace}/{name}"
    if host.casefold() not in {"registry.ollama.ai", "ollama.com"}:
        name = f"{host}/{name}"
    return name


def _hugging_face_entry(
    root: Path,
    config_path: Path,
    candidates: list[Path],
    selected_backend: str,
) -> ModelEntry | None:
    folder = config_path.parent
    weights = [
        item
        for item in candidates
        if item.parent == folder and item.suffix.casefold() == ".safetensors"
    ]
    if not weights:
        return None
    size = sum(_file_size(item) for item in weights)
    if size <= 0:
        return None
    config = _read_json(config_path)
    name = _hugging_face_name(root, folder)
    quantization = _quantization_from_config(config)
    return _entry(
        name=name,
        model_format="Hugging Face / safetensors",
        size_bytes=size,
        quantization=quantization,
        supports_vision=_config_supports_vision(config),
        source_folder=str(folder),
        source_path=str(config_path),
        compatible_backend="Safetensors / Hugging Face",
        selected_backend=selected_backend,
        compatible=False if selected_backend == "lmstudio" else None,
    )


def _hugging_face_name(root: Path, folder: Path) -> str:
    for parent in (folder, *folder.parents):
        if parent.name.casefold().startswith("models--"):
            return parent.name[len("models--") :].replace("--", "/")
        if parent == root:
            break
    try:
        relative = folder.relative_to(root)
    except ValueError:
        return folder.name
    return str(relative).replace("\\", "/") or folder.name


def _config_supports_vision(value: Any) -> bool:
    keys: list[str] = []
    model_names: list[str] = []

    def collect(item: Any) -> None:
        if isinstance(item, dict):
            for key, child in item.items():
                keys.append(str(key).casefold())
                collect(child)
        elif isinstance(item, list):
            for child in item:
                collect(child)
        elif isinstance(item, str):
            model_names.append(item.casefold())

    collect(value)
    if any(
        marker in key
        for key in keys
        for marker in ("vision_config", "image_processor", "vision_tower", "image_token", "visual")
    ):
        return True
    model_text = " ".join(model_names)
    return bool(re.search(r"llava|vision|(?:^|[_-])vl(?:$|[_-])", model_text))


def _quantization_from_config(config: dict[str, Any]) -> str | None:
    quantization = config.get("quantization_config")
    if not isinstance(quantization, dict):
        return None
    method = quantization.get("quant_method") or quantization.get("quantization_method")
    bits = quantization.get("bits")
    if isinstance(method, str) and isinstance(bits, (int, float)):
        return f"{method} {int(bits)}-bit"
    if isinstance(method, str):
        return method
    return None


def _read_json(path: Path) -> dict[str, Any]:
    if path.stat().st_size > 4 * 1024**2:
        raise ValueError("arquivo de metadados acima do limite de leitura")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("metadados em formato inválido")
    return data


def _quantization_from_text(value: str) -> str | None:
    match = _QUANTIZATION.search(value)
    return match.group(0).upper() if match else None


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _entry(
    *,
    name: str,
    model_format: str,
    size_bytes: int,
    quantization: str | None,
    supports_vision: bool | None,
    source_folder: str,
    source_path: str,
    compatible_backend: str,
    selected_backend: str,
    compatible: bool | None,
) -> ModelEntry:
    estimated_vram = round(size_bytes * VRAM_MARGIN)
    return ModelEntry(
        name=name,
        format=model_format,
        size_bytes=size_bytes,
        quantization=quantization,
        supports_vision=supports_vision,
        estimated_vram_bytes=estimated_vram,
        fits_vram=estimated_vram <= VRAM_LIMIT_BYTES,
        source_folder=source_folder,
        source_path=source_path,
        compatible_backend=compatible_backend,
        compatible_with_active_backend=compatible,
    )


def _append_unique(
    entries: list[ModelEntry],
    seen: set[tuple[str, str]],
    entry: ModelEntry,
) -> None:
    key = (entry.format.casefold(), str(Path(entry.source_path).resolve()).casefold())
    if key not in seen:
        entries.append(entry)
        seen.add(key)
