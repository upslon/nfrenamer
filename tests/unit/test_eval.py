import csv
from pathlib import Path

import pymupdf

from nfrenamer.eval import calculate_metrics, load_gold_pairs
from nfrenamer.models import DocumentResult, RowStatus


def test_evaluation_metrics_count_exact_review_and_confident_error() -> None:
    pairs = [
        (
            DocumentResult(
                path=Path("a.jpg"),
                proposed_filename="20260410-0826.jpg",
                status=RowStatus.OK,
            ),
            "20260410-0826.jpg",
        ),
        (
            DocumentResult(path=Path("b.jpg"), proposed_filename="", status=RowStatus.REVIEW),
            "20260411-0826.jpg",
        ),
        (
            DocumentResult(
                path=Path("c.jpg"),
                proposed_filename="20260412-0826.jpg",
                status=RowStatus.OK,
            ),
            "20260413-0826.jpg",
        ),
    ]

    metrics = calculate_metrics(pairs)

    assert metrics.total == 3
    assert metrics.exact == 1
    assert metrics.reviewed == 1
    assert metrics.confident_errors == 1
    assert metrics.errors == 0


def test_gold_evaluator_reads_native_text_pdf(tmp_path: Path) -> None:
    pdf_path = tmp_path / "nota.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "NFC-e 10/04/2026 08:26:00")
    document.save(pdf_path)
    document.close()
    with (tmp_path / "gabarito.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["arquivo", "nome esperado"])
        writer.writeheader()
        writer.writerow({"arquivo": "nota.pdf", "nome esperado": "20260410-0826.pdf"})

    pairs, unresolved = load_gold_pairs(tmp_path)
    metrics = calculate_metrics(pairs)

    assert unresolved == 0
    assert metrics.total == 1
    assert metrics.exact == 1
