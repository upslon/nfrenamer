from datetime import date
from pathlib import Path

import pytest

from nfrenamer.llm.backend import AIExtraction, LMStudioBackend, LocalBackendError
from nfrenamer.llm.config import LLMSettings, load_settings, save_settings
from nfrenamer.llm.service import apply_ai_extraction, should_use_fallback
from nfrenamer.models import DocumentResult, RowStatus


def test_settings_round_trip_uses_toml(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    settings = LLMSettings(
        lmstudio_url="http://localhost:1234/v1",
        fallback_model="vision-local",
        model_folders=[r"E:\AI\LM_STUDIO\MODELS"],
    )

    save_settings(settings, path)
    loaded = load_settings(path)

    assert loaded.fallback_model == "vision-local"
    assert loaded.model_folders == [r"E:\AI\LM_STUDIO\MODELS"]


def test_load_settings_creates_defaults_on_first_use(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "config.toml"

    settings = load_settings(path)

    assert path.exists()
    assert settings.backend == "lmstudio"
    assert settings.fallback_model == ""


@pytest.mark.parametrize(
    "url",
    ["http://localhost:1234/v1", "http://127.0.0.1:1234/v1", "http://[::1]:1234/v1"],
)
def test_backend_accepts_loopback_urls(url: str) -> None:
    backend = LMStudioBackend(LLMSettings(lmstudio_url=url))

    assert backend.base_url == url


def test_backend_rejects_non_local_urls() -> None:
    with pytest.raises(LocalBackendError, match="endereço HTTP local"):
        LMStudioBackend(LLMSettings(lmstudio_url="http://example.com/v1"))


def test_ai_date_without_rule_date_requires_manual_review() -> None:
    result = DocumentResult(path=Path("documento.png"), status=RowStatus.REVIEW)
    extraction = AIExtraction(
        tipo_documento="nfce_cupom",
        data="2026-04-30",
        hora="20:45",
        legivel=True,
        de_onde_veio_a_data="protocolo de autorização",
    )

    apply_ai_extraction(result, extraction)

    assert result.transaction_date == date(2026, 4, 30)
    assert result.transaction_time == "20:45"
    assert result.ai_transaction_date == date(2026, 4, 30)
    assert result.proposed_filename == "20260430-2045.png"
    assert result.status == RowStatus.REVIEW


def test_ai_date_conflict_keeps_rule_suggestion_and_marks_review() -> None:
    result = DocumentResult(
        path=Path("documento.png"),
        transaction_date=date(2026, 4, 10),
        transaction_time="08:26",
        proposed_filename="20260410-0826.png",
        status=RowStatus.OK,
    )
    extraction = AIExtraction(
        tipo_documento="nfce_cupom",
        data="2026-04-30",
        hora="20:45",
        legivel=True,
    )

    apply_ai_extraction(result, extraction)

    assert result.transaction_date == date(2026, 4, 10)
    assert result.proposed_filename == "20260410-0826.png"
    assert result.ai_transaction_date == date(2026, 4, 30)
    assert result.status == RowStatus.REVIEW


def test_invalid_ai_date_is_not_applied() -> None:
    result = DocumentResult(path=Path("documento.png"), status=RowStatus.REVIEW)
    extraction = AIExtraction(
        tipo_documento="nfce_cupom",
        data="2026-02-30",
        hora="20:45",
        legivel=True,
    )

    apply_ai_extraction(result, extraction)

    assert result.transaction_date is None
    assert result.proposed_filename == ""
    assert result.status == RowStatus.REVIEW


def test_fallback_requires_explicit_fallback_model() -> None:
    result = DocumentResult(path=Path("documento.png"), transaction_date=None)

    assert not should_use_fallback(result, LLMSettings())
    assert should_use_fallback(result, LLMSettings(fallback_model="vision-local"))
