"""Apply conservative local model results to document rows."""

from __future__ import annotations

from nfrenamer.llm.backend import AIExtraction, LMStudioBackend, LocalBackendError
from nfrenamer.llm.config import LLMSettings
from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.parsing.dates import extract_transaction_datetime
from nfrenamer.renamer.naming import build_filename


def should_use_fallback(result: DocumentResult, settings: LLMSettings) -> bool:
    """Return whether OCR uncertainty meets the configured AI fallback rules."""
    if not settings.fallback_model:
        return False
    reason = (result.message or "").casefold()
    return (
        result.transaction_date is None
        or (result.confidence is not None and result.confidence < settings.min_ocr_confidence)
        or "diferença superior a um dia" in reason
        or "hora não foi encontrada" in reason
    )


def apply_ai_extraction(result: DocumentResult, extraction: AIExtraction) -> None:
    """Validate and attach an AI suggestion while preserving rule results."""
    result.ai_document_type = extraction.tipo_documento
    if extraction.legivel is False:
        result.status = RowStatus.REVIEW
        result.message = "A IA local informou que o documento não está legível; confira a prévia."
        return

    if extraction.data is None:
        result.status = RowStatus.REVIEW
        result.message = "A IA local não encontrou uma data visível; confira a prévia."
        return

    ai_input = f"Data: {extraction.data} {extraction.hora or ''}"
    parsed = extract_transaction_datetime(ai_input)
    if parsed.value is None or (extraction.hora is not None and not parsed.has_time):
        result.status = RowStatus.REVIEW
        result.message = "A data sugerida pela IA passou pela validação como inválida."
        return

    ai_datetime = parsed.value
    result.ai_transaction_date = ai_datetime.date()
    result.ai_transaction_time = ai_datetime.strftime("%H:%M") if extraction.hora else None
    if extraction.emitente and not result.issuer:
        result.issuer = extraction.emitente
    if extraction.valor_total and not result.total_value:
        result.total_value = extraction.valor_total

    if result.transaction_date is not None:
        rule_datetime = result.transaction_datetime
        same_date = rule_datetime is not None and rule_datetime.date() == ai_datetime.date()
        same_time = not extraction.hora or (
            rule_datetime is not None
            and rule_datetime.strftime("%H:%M") == ai_datetime.strftime("%H:%M")
        )
        if not (same_date and same_time):
            result.status = RowStatus.REVIEW
            result.message = (
                "A data/hora sugerida pela IA diverge da extração por regras. Compare os campos."
            )
        return

    result.transaction_date = ai_datetime.date()
    result.transaction_time = ai_datetime.strftime("%H:%M") if extraction.hora else "00:00"
    result.date_source = f"IA local: {extraction.de_onde_veio_a_data or 'campo visível'}"
    result.proposed_filename = build_filename(ai_datetime, result.path.suffix)
    result.status = RowStatus.REVIEW
    result.message = "A IA sugeriu uma data; confira e confirme a linha antes de renomear."


def reanalyze_document(
    result: DocumentResult,
    image: bytes,
    settings: LLMSettings,
    model: str | None = None,
) -> DocumentResult:
    """Run the local vision model and conservatively update a row."""
    selected_model = model or settings.fallback_model or settings.model
    if not selected_model:
        raise LocalBackendError("Configure um modelo do LM Studio para usar a reanálise com IA.")
    extraction = LMStudioBackend(settings).extract(image, selected_model)
    apply_ai_extraction(result, extraction)
    return result
