from datetime import datetime
from pathlib import Path

from nfrenamer.renamer.naming import build_filename, reserve_unique_name, sanitize_component


def test_build_filename_uses_lowercase_original_extension() -> None:
    assert build_filename(datetime(2026, 4, 30, 20, 45), ".JPG") == "20260430-2045.jpg"


def test_sanitize_component_handles_reserved_and_invalid_names() -> None:
    assert sanitize_component("CON") == "_CON"
    assert sanitize_component("cupom: loja?") == "cupom_ loja_"


def test_collision_uses_case_insensitive_numbered_suffix(tmp_path: Path) -> None:
    (tmp_path / "20260430-2045.jpg").write_bytes(b"existing")

    result = reserve_unique_name(tmp_path, "20260430-2045.jpg", set())

    assert result == "20260430-2045-2.jpg"


def test_two_planned_files_get_distinct_names(tmp_path: Path) -> None:
    first_source = tmp_path / "first.png"
    second_source = tmp_path / "second.png"
    first_source.write_bytes(b"first")
    second_source.write_bytes(b"second")
    reserved: set[str] = set()

    first = reserve_unique_name(tmp_path, "20260430-2045.png", reserved, first_source)
    second = reserve_unique_name(tmp_path, "20260430-2045.png", reserved, second_source)

    assert first == "20260430-2045.png"
    assert second == "20260430-2045-2.png"
