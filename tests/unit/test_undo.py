from pathlib import Path

from nfrenamer.renamer.undo import RenameOperation, apply_renames, undo_last_batch


def test_applied_batch_can_be_undone(tmp_path: Path) -> None:
    source = tmp_path / "nota original.png"
    target = tmp_path / "20260430-2045.png"
    logs = tmp_path / "undo"
    source.write_bytes(b"conteudo de teste")

    log_path, errors = apply_renames([RenameOperation(source, target)], logs)

    assert log_path.exists()
    assert not errors
    assert target.exists()
    _, undo_errors, restored = undo_last_batch(logs)

    assert not undo_errors
    assert restored == 1
    assert source.read_bytes() == b"conteudo de teste"
    assert not target.exists()


def test_undo_refuses_to_overwrite_original_path(tmp_path: Path) -> None:
    source = tmp_path / "nota original.png"
    target = tmp_path / "20260430-2045.png"
    logs = tmp_path / "undo"
    source.write_bytes(b"conteudo original")
    apply_renames([RenameOperation(source, target)], logs)
    source.write_bytes(b"outro conteudo")

    _, errors, restored = undo_last_batch(logs)

    assert errors
    assert restored == 0
    assert source.read_bytes() == b"outro conteudo"
    assert target.read_bytes() == b"conteudo original"
