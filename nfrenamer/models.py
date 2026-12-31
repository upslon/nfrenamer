"""Shared validated models for scanned documents and renaming plans."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class RowStatus(StrEnum):
    OK = "ok"
    REVIEW = "revisar"
    IGNORE = "ignorar?"
    ERROR = "erro"


class DocumentResult(BaseModel):
    """User-facing extraction result for one file or PDF page."""

    model_config = ConfigDict(frozen=False)

    path: Path
    page_number: int | None = None
    document_type: str = "outro_nao_fiscal"
    issuer: str | None = None
    total_value: str | None = None
    transaction_date: date | None = None
    transaction_time: str | None = None
    date_source: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    proposed_filename: str = ""
    ai_document_type: str | None = None
    ai_transaction_date: date | None = None
    ai_transaction_time: str | None = None
    status: RowStatus = RowStatus.REVIEW
    message: str | None = None

    @property
    def display_path(self) -> str:
        if self.page_number is None:
            return str(self.path)
        return f"{self.path} (página {self.page_number})"

    @property
    def transaction_datetime(self) -> datetime | None:
        if self.transaction_date is None or self.transaction_time is None:
            return None
        hour, minute = (int(part) for part in self.transaction_time.split(":"))
        return datetime.combine(self.transaction_date, datetime.min.time()).replace(
            hour=hour,
            minute=minute,
        )
