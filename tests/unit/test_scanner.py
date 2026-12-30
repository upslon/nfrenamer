from pathlib import Path

import pymupdf

from nfrenamer.ingest.scanner import scan_path
from nfrenamer.ocr.rapid import RapidOCREngine


def _make_pdf(path: Path, page_texts: list[str]) -> None:
    document = pymupdf.open()
    for text in page_texts:
        page = document.new_page()
        page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def test_pdf_pages_are_scanned_independently_without_initializing_ocr(tmp_path: Path) -> None:
    pdf_path = tmp_path / "duas notas.pdf"
    _make_pdf(
        pdf_path,
        [
            "NFC-e 10/04/2026 08:26:00",
            "NFC-e 11/04/2026 09:27:00",
        ],
    )

    documents = list(scan_path(pdf_path, RapidOCREngine()))

    assert [document.page_number for document in documents] == [1, 2]
    assert [document.page_count for document in documents] == [2, 2]
    assert "10/04/2026" in documents[0].text
    assert "11/04/2026" in documents[1].text
