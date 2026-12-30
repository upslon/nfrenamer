from datetime import date

import pytest

from nfrenamer.parsing.dates import extract_transaction_datetime

TODAY = date(2026, 5, 30)


@pytest.mark.parametrize(
    ("text", "expected", "expected_status"),
    [
        ("10/04/2026 - 08:26:00 - Cupom: 00631352", "20260410-0826", "ok"),
        ("Emis:30:04:2026 20:45:04", "20260430-2045", "ok"),
        (
            "NFC-e 000300415 Serie 052 25/03/2026 19:14:\n51",
            "20260325-1914",
            "ok",
        ),
        ("DATA: 11/03/2026 18:48:38", "20260311-1848", "ok"),
        (
            "DANFE\nDATA DA EMISSÃO 28/04/2026\nHORA DA SAÍDA 12:12:43",
            "20260428-1212",
            "ok",
        ),
        (
            "Ticket estacionamento\nData: 10/04/2026\nEntrada: 20:29\nPagamento: 10/04/2026 23:14",
            "20260410-2314",
            "ok",
        ),
        ("18/05/26", "20260518-0000", "revisar"),
    ],
)
def test_extract_required_examples(text: str, expected: str, expected_status: str) -> None:
    result = extract_transaction_datetime(text, today=TODAY)

    assert result.value is not None
    assert result.value.strftime("%Y%m%d-%H%M") == expected
    assert result.status == expected_status


def test_authorization_has_priority_over_emission() -> None:
    text = """Emis: 09/04/2026 10:00:00
Protocolo de Autorização 10/04/2026 08:54"""

    result = extract_transaction_datetime(text, today=TODAY)

    assert result.value is not None
    assert result.value.strftime("%Y%m%d-%H%M") == "20260410-0854"
    assert result.source == "autorização/protocolo"


def test_iso_timestamp_with_timezone_is_parsed() -> None:
    result = extract_transaction_datetime(
        "Prot. Autor.: 2026-04-30T20:45:05-03:00",
        today=TODAY,
    )

    assert result.value is not None
    assert result.value.strftime("%Y%m%d-%H%M") == "20260430-2045"
    assert result.source == "autorização/protocolo"


def test_distant_lower_priority_date_requires_review() -> None:
    text = """Protocolo de Autorização 10/04/2026 08:54
DATA: 01/03/2026 18:48:38"""

    result = extract_transaction_datetime(text, today=TODAY)

    assert result.value is not None
    assert result.status == "revisar"
    assert "diferença" in (result.reason or "")


def test_print_date_is_ignored() -> None:
    result = extract_transaction_datetime("Data/Hora Impressão: 10/04/2026 08:54", today=TODAY)

    assert result.value is None
    assert result.status == "revisar"


def test_ocr_confusions_are_corrected_inside_date_and_time() -> None:
    result = extract_transaction_datetime("Emis: 3O:O4:2O26 2O:4S:O4", today=TODAY)

    assert result.value is not None
    assert result.value.strftime("%Y%m%d-%H%M") == "20260430-2045"


def test_portuguese_abbreviated_month_uses_current_year_and_review() -> None:
    result = extract_transaction_datetime("16/Mai", today=TODAY)

    assert result.value is not None
    assert result.value.strftime("%Y%m%d-%H%M") == "20260516-0000"
    assert result.status == "revisar"
