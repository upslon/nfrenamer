"""Turn scanned text into conservative, user-facing extraction results."""

from __future__ import annotations

from pathlib import Path

from nfrenamer.ingest.scanner import ScannedDocument, scan_path
from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.ocr.rapid import RapidOCREngine
from nfrenamer.parsing.classify import classify_document
from nfrenamer.parsing.dates import extract_transaction_datetime
from nfrenamer.renamer.naming import build_filename


def analyze_scanned_document(document: ScannedDocument) -> DocumentResult:
    extraction = extract_transaction_datetime(document.text)
    document_type = classify_document(document.text)
    status = RowStatus(extraction.status)
    message = extraction.reason
    if document_type == "outro_nao_fiscal":
        status = RowStatus.IGNORE
        message = "Tipo não fiscal ou não identificado; confirme antes de renomear."
    elif document.page_count > 1:
        status = RowStatus.REVIEW
        message = "PDF com várias páginas; divisão automática não está disponível."

    proposed = ""
    if extraction.value is not None:
        proposed = build_filename(extraction.value, document.path.suffix)

    return DocumentResult(
        path=document.path,
        page_number=document.page_number,
        document_type=document_type,
        transaction_date=extraction.value.date() if extraction.value else None,
        transaction_time=extraction.value.strftime("%H:%M") if extraction.value else None,
        date_source=extraction.source,
        confidence=document.confidence,
        proposed_filename=proposed,
        status=status,
        message=message,
    )


def analyze_path(path: Path, engine: RapidOCREngine) -> list[DocumentResult]:
    return [analyze_scanned_document(document) for document in scan_path(path, engine)]
