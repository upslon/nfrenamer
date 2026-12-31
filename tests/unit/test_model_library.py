import json
from pathlib import Path

from nfrenamer.llm.model_library import mark_loaded_models, scan_model_folders


def test_scans_gguf_and_pairs_mmproj_read_only(tmp_path: Path) -> None:
    model_folder = tmp_path / "publisher" / "vision-model"
    model_folder.mkdir(parents=True)
    model_path = model_folder / "vision-model-Q4_K_M.gguf"
    projector_path = model_folder / "mmproj-vision-model-f16.gguf"
    model_path.write_bytes(b"model weights")
    projector_path.write_bytes(b"vision weights")

    inventory = mark_loaded_models(scan_model_folders([str(tmp_path)]), ["publisher/vision-model"])

    assert len(inventory.entries) == 1
    entry = inventory.entries[0]
    assert entry.name == "publisher/vision-model"
    assert entry.quantization == "Q4_K_M"
    assert entry.supports_vision
    assert entry.loaded_in_active_backend
    assert entry.size_bytes == model_path.stat().st_size + projector_path.stat().st_size
    assert model_path.read_bytes() == b"model weights"


def test_scans_ollama_manifest_and_maps_blob_digests(tmp_path: Path) -> None:
    model_root = tmp_path / "ollama"
    manifest_path = model_root / "manifests" / "registry.ollama.ai" / "library" / "gemma3" / "12b"
    blob_folder = model_root / "blobs"
    manifest_path.parent.mkdir(parents=True)
    blob_folder.mkdir()
    model_digest = "sha256:" + "a" * 64
    projector_digest = "sha256:" + "b" * 64
    config_digest = "sha256:" + "c" * 64
    model_blob = blob_folder / (model_digest.replace(":", "-"))
    projector_blob = blob_folder / (projector_digest.replace(":", "-"))
    config_blob = blob_folder / (config_digest.replace(":", "-"))
    model_blob.write_bytes(b"ollama model")
    projector_blob.write_bytes(b"projector")
    config_blob.write_bytes(b"{}")
    manifest = {
        "schemaVersion": 2,
        "config": {"digest": config_digest, "size": config_blob.stat().st_size},
        "layers": [
            {
                "mediaType": "application/vnd.ollama.image.model",
                "digest": model_digest,
                "size": model_blob.stat().st_size,
            },
            {
                "mediaType": "application/vnd.ollama.image.projector",
                "digest": projector_digest,
                "size": projector_blob.stat().st_size,
            },
        ],
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    inventory = scan_model_folders([str(model_root)])

    assert len(inventory.entries) == 1
    entry = inventory.entries[0]
    assert entry.name == "gemma3:12b"
    assert entry.format == "Ollama"
    assert entry.supports_vision
    assert entry.compatible_with_active_backend is False
    assert entry.size_bytes == sum(
        path.stat().st_size for path in (model_blob, projector_blob, config_blob)
    )
    assert manifest_path.exists()
    assert model_blob.exists()


def test_scans_hugging_face_safetensors_and_detects_vision(tmp_path: Path) -> None:
    snapshot = tmp_path / "hub" / "models--org--vision-model" / "snapshots" / "abc123"
    snapshot.mkdir(parents=True)
    config_path = snapshot / "config.json"
    weight_path = snapshot / "model.safetensors"
    config_path.write_text(
        json.dumps(
            {
                "architectures": ["Qwen2_5_VLForConditionalGeneration"],
                "model_type": "qwen2_5_vl",
                "vision_config": {"hidden_size": 128},
            }
        ),
        encoding="utf-8",
    )
    weight_path.write_bytes(b"safetensors weights")

    inventory = scan_model_folders([str(tmp_path / "hub")])

    assert len(inventory.entries) == 1
    entry = inventory.entries[0]
    assert entry.name == "org/vision-model"
    assert entry.format == "Hugging Face / safetensors"
    assert entry.supports_vision
    assert entry.compatible_with_active_backend is False
    assert entry.size_bytes == weight_path.stat().st_size
