"""Extract transaction date and time from OCR or native PDF text."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

_OCR_DIGITS = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "S": "5", "B": "8"})
_DATE_PATTERN = re.compile(
    r"(?<![\w])(?P<date>(?:[0-9OIlSBo]{4}[./:-][0-9OIlSBo]{1,2}[./:-][0-9OIlSBo]{1,2})"
    r"|(?:[0-9OIlSBo]{1,2}[./:-][0-9OIlSBo]{1,2}[./:-][0-9OIlSBo]{2,4})"
    r"|(?:[0-9OIlSBo]{1,2}\s*[/.-]\s*[A-Za-zÀ-ÿ]{3,9}))"
)
_TIME_PATTERN = re.compile(
    r"(?<!\w)(?P<hour>[0-9OIlSBo]{1,2})\s*[:h.]\s*"
    r"(?P<minute>[0-9OIlSBo]{2})(?:\s*[:.]\s*(?P<second>[0-9OIlSBo]{2}))?"
    r"(?!\d)",
    re.IGNORECASE,
)
_MONTHS = {
    "jan": 1,
    "janeiro": 1,
    "fev": 2,
    "fevereiro": 2,
    "mar": 3,
    "março": 3,
    "marco": 3,
    "abr": 4,
    "abril": 4,
    "mai": 5,
    "maio": 5,
    "jun": 6,
    "junho": 6,
    "jul": 7,
    "julho": 7,
    "ago": 8,
    "agosto": 8,
    "set": 9,
    "setembro": 9,
    "out": 10,
    "outubro": 10,
    "nov": 11,
    "novembro": 11,
    "dez": 12,
    "dezembro": 12,
}


@dataclass(frozen=True)
class DateCandidate:
    value: datetime
    priority: int
    source: str
    has_time: bool


@dataclass(frozen=True)
class DateExtraction:
    value: datetime | None
    source: str | None
    status: str
    has_time: bool
    reason: str | None = None


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(char for char in normalized if not unicodedata.combining(char)).casefold()


def _join_wrapped_times(text: str) -> list[str]:
    lines = [line.strip() for line in text.replace("\r", "").split("\n") if line.strip()]
    joined: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if (
            index + 1 < len(lines)
            and re.search(r"\b[0-9OIlSBo]{1,2}[:.][0-9OIlSBo]{2}[:.]\s*$", line)
            and re.fullmatch(r"[0-9OIlSBo]{2}\b", lines[index + 1])
        ):
            line = f"{line}{lines[index + 1]}"
            index += 1
        joined.append(line)
        index += 1
    return joined


def _parse_date(raw: str, today: date) -> tuple[date, bool] | None:
    value = raw.translate(_OCR_DIGITS).strip().replace(" ", "")
    month_match = re.fullmatch(r"(\d{1,2})[/.-]([A-Za-zÀ-ÿ]{3,9})", value)
    try:
        if month_match:
            day = int(month_match.group(1))
            month_name = _fold(month_match.group(2))
            month = next(
                (number for name, number in _MONTHS.items() if _fold(name) == month_name),
                None,
            )
            if month is None:
                return None
            parsed = date(today.year, month, day)
            return parsed, False

        parts = re.split(r"[./:-]", value)
        if len(parts) != 3:
            return None
        if len(parts[0]) == 4:
            year, month, day = (int(part) for part in parts)
        else:
            day, month, year = (int(part) for part in parts)
            if year < 100:
                year += 2000
        parsed = date(year, month, day)
    except ValueError:
        return None

    if parsed < date(2000, 1, 1) or parsed > today + timedelta(days=1):
        return None
    return parsed, True


def _time_after(line: str, start: int = 0) -> time | None:
    search_text = line[start:]
    if start > 0 and search_text and search_text[0] in "Tt" and line[start - 1].isdigit():
        search_text = search_text[1:]
    match = _TIME_PATTERN.search(search_text)
    if not match:
        return None
    converted = {
        key: value.translate(_OCR_DIGITS) for key, value in match.groupdict().items() if value
    }
    try:
        hour = int(converted["hour"])
        minute = int(converted["minute"])
        second = int(converted.get("second", "0"))
        return time(hour, minute, second)
    except ValueError:
        return None


def _line_candidates(line: str, today: date) -> list[tuple[date, time | None, bool]]:
    candidates: list[tuple[date, time | None, bool]] = []
    for match in _DATE_PATTERN.finditer(line):
        parsed = _parse_date(match.group("date"), today)
        if parsed is None:
            continue
        parsed_date, has_year = parsed
        parsed_time = _time_after(line, match.end())
        candidates.append((parsed_date, parsed_time, has_year))
    return candidates


def _candidate_from_line(
    line: str,
    priority: int,
    source: str,
    today: date,
    fallback_time: time | None = None,
) -> DateCandidate | None:
    for parsed_date, parsed_time, _has_year in _line_candidates(line, today):
        effective_time = parsed_time or fallback_time
        return DateCandidate(
            datetime.combine(parsed_date, effective_time or time.min),
            priority,
            source,
            effective_time is not None,
        )
    return None


def _is_ignored_line(line: str) -> bool:
    folded = _fold(line)
    return any(
        marker in folded
        for marker in ("vencimento", "validade", "data/hora impressao", "impresso em", "impressao:")
    )


def extract_transaction_datetime(text: str, today: date | None = None) -> DateExtraction:
    """Apply the priority rules and return a validated transaction timestamp."""
    current_day = today or date.today()
    lines = _join_wrapped_times(text)
    candidates: list[DateCandidate] = []

    for line in lines:
        folded = _fold(line)
        if _is_ignored_line(line):
            continue
        if any(word in folded for word in ("protocolo", "autorizacao", "prot. autor")):
            candidate = _candidate_from_line(line, 1, "autorização/protocolo", current_day)
            if candidate:
                candidates.append(candidate)
        if "emis" in folded or "nfc-e" in folded or "nfce" in folded:
            candidate = _candidate_from_line(line, 2, "emissão", current_day)
            if candidate and candidate.has_time:
                candidates.append(candidate)
        if "cupom" in folded:
            candidate = _candidate_from_line(line, 3, "linha do cupom", current_day)
            if candidate:
                candidates.append(candidate)

    emission_date: date | None = None
    danfe_time: time | None = None
    payment_time: time | None = None
    payment_date: date | None = None
    generic_candidates: list[DateCandidate] = []
    date_only: list[DateCandidate] = []

    for line in lines:
        folded = _fold(line)
        if _is_ignored_line(line):
            continue
        line_dates = _line_candidates(line, current_day)
        if "data da emissao" in folded:
            if line_dates:
                emission_date = line_dates[0][0]
        if "hora da saida" in folded or "hora da entrada" in folded:
            danfe_time = _time_after(line)
        if any(word in folded for word in ("pagamento", "pago", "pagou")):
            if line_dates:
                payment_date = line_dates[0][0]
                payment_time = line_dates[0][1] or _time_after(line)
            else:
                payment_time = _time_after(line)
        if any(word in folded for word in ("data", "date", "emissao")):
            candidate = _candidate_from_line(line, 6, "data/hora genérica", current_day)
            if candidate:
                generic_candidates.append(candidate)
        for parsed_date, parsed_time, _has_year in line_dates:
            if parsed_time is None:
                date_only.append(
                    DateCandidate(datetime.combine(parsed_date, time.min), 7, "somente data", False)
                )

    if emission_date is not None and danfe_time is not None:
        candidates.append(
            DateCandidate(
                datetime.combine(emission_date, danfe_time),
                4,
                "data da emissão + hora da saída/entrada",
                True,
            )
        )
    if payment_time is not None:
        if payment_date is None:
            payment_date = next(
                (
                    item[0]
                    for line in lines
                    if not _is_ignored_line(line)
                    for item in _line_candidates(line, current_day)
                ),
                None,
            )
        if payment_date is not None:
            candidates.append(
                DateCandidate(
                    datetime.combine(payment_date, payment_time),
                    5,
                    "horário do pagamento",
                    True,
                )
            )
    candidates.extend(generic_candidates)

    if not candidates and date_only:
        selected = min(date_only, key=lambda item: item.priority)
        return DateExtraction(
            selected.value, selected.source, "revisar", False, "A hora não foi encontrada."
        )
    if not candidates:
        return DateExtraction(None, None, "revisar", False, "Nenhuma data válida foi encontrada.")

    selected = min(candidates, key=lambda item: item.priority)
    divergent = any(
        abs((item.value.date() - selected.value.date()).days) > 1 for item in candidates
    )
    if divergent:
        return DateExtraction(
            selected.value,
            selected.source,
            "revisar",
            selected.has_time,
            "Foram encontradas datas com diferença superior a um dia.",
        )
    if not selected.has_time:
        return DateExtraction(
            selected.value,
            selected.source,
            "revisar",
            False,
            "A hora não foi encontrada ou não passou pela validação.",
        )
    return DateExtraction(selected.value, selected.source, "ok", selected.has_time)
