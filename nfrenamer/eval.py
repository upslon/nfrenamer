"""Evaluate filename proposals against a local gold CSV without printing OCR text."""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.ocr.rapid import RapidOCREngine
from nfrenamer.pipeline import analyze_path


@dataclass(frozen=True)
class EvaluationMetrics:
    total: int
    exact: int
    reviewed: int
    confident_errors: int
    errors: int


def calculate_metrics(pairs: list[tuple[DocumentResult, str]]) -> EvaluationMetrics:
    total = len(pairs)
    exact = sum(
        bool(result.proposed_filename)
        and result.proposed_filename.casefold() == expected.casefold()
        for result, expected in pairs
    )
    reviewed = sum(result.status == RowStatus.REVIEW for result, _expected in pairs)
    confident_errors = sum(
        result.status == RowStatus.OK and result.proposed_filename.casefold() != expected.casefold()
        for result, expected in pairs
    )
    errors = sum(result.status == RowStatus.ERROR for result, _expected in pairs)
    return EvaluationMetrics(total, exact, reviewed, confident_errors, errors)


def _resolve_gold_file(root: Path, filename: str) -> Path | None:
    candidate = (root / filename).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    matches = [path for path in root.rglob(Path(filename).name) if path.is_file()]
    return matches[0] if len(matches) == 1 else None


def load_gold_pairs(gold_directory: Path) -> tuple[list[tuple[DocumentResult, str]], int]:
    root = gold_directory.resolve()
    manifest = root / "gabarito.csv"
    if not manifest.is_file():
        raise ValueError(f"Arquivo gabarito.csv não encontrado em {gold_directory}")

    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if (
            not reader.fieldnames
            or "arquivo" not in reader.fieldnames
            or "nome esperado" not in reader.fieldnames
        ):
            raise ValueError("O gabarito.csv precisa ter as colunas 'arquivo' e 'nome esperado'.")
        rows = list(reader)

    engine = RapidOCREngine()
    pairs: list[tuple[DocumentResult, str]] = []
    unresolved = 0
    for row in rows:
        filename = (row.get("arquivo") or "").strip()
        expected = (row.get("nome esperado") or "").strip()
        if not filename or not expected:
            unresolved += 1
            continue
        path = _resolve_gold_file(root, filename)
        if path is None:
            unresolved += 1
            continue
        try:
            results = analyze_path(path, engine)
        except Exception:
            results = [DocumentResult(path=path, status=RowStatus.ERROR)]
        if not results:
            results = [DocumentResult(path=path, status=RowStatus.ERROR)]
        pairs.append((results[0], expected))
    return pairs, unresolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Avalia propostas contra um gabarito local.")
    parser.add_argument("gold_directory", type=Path)
    args = parser.parse_args(argv)
    try:
        pairs, unresolved = load_gold_pairs(args.gold_directory)
    except (OSError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    metrics = calculate_metrics(pairs)
    total = metrics.total
    if total == 0:
        print("Nenhuma linha válida foi avaliada.")
        return 1
    print(f"Documentos avaliados: {total}")
    print(f"Acerto exato: {metrics.exact / total:.1%} ({metrics.exact}/{total})")
    print(f"Taxa de revisão: {metrics.reviewed / total:.1%} ({metrics.reviewed}/{total})")
    print(f"Erros confiantes: {metrics.confident_errors} (status ok com nome divergente)")
    print(f"Erros de leitura: {metrics.errors}")
    if unresolved:
        print(f"Linhas sem arquivo ou gabarito utilizável: {unresolved}")
    return 1 if metrics.errors or unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main())
