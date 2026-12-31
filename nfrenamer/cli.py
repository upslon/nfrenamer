"""Command-line interface for scanning and safely renaming local files."""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from pathlib import Path

from nfrenamer.ingest.scanner import discover_files
from nfrenamer.models import DocumentResult, RowStatus
from nfrenamer.ocr.rapid import RapidOCREngine
from nfrenamer.pipeline import analyze_path
from nfrenamer.renamer.naming import reserve_unique_name
from nfrenamer.renamer.undo import RenameOperation, apply_renames, undo_last_batch

LOGGER = logging.getLogger("nfrenamer")
CSV_FIELDS = [
    "arquivo_original",
    "pagina",
    "tipo",
    "emitente",
    "valor_total",
    "data",
    "hora",
    "nome_proposto",
    "fonte_da_data",
    "confianca",
    "status",
    "mensagem",
    "tipo_ia",
    "data_ia",
    "hora_ia",
]


def _error_result(path: Path, exc: Exception) -> DocumentResult:
    return DocumentResult(
        path=path,
        status=RowStatus.ERROR,
        message=f"Falha ao processar o arquivo: {exc}",
    )


def scan_folder(folder: Path) -> list[DocumentResult]:
    if not folder.exists() or not folder.is_dir():
        raise ValueError(f"A pasta não existe ou não pode ser lida: {folder}")
    engine = RapidOCREngine()
    results: list[DocumentResult] = []
    for path in discover_files(folder):
        try:
            results.extend(analyze_path(path, engine))
        except Exception as exc:  # Keep one file failure from stopping the batch.
            LOGGER.warning("Falha ao ler %s: %s", path, exc)
            results.append(_error_result(path, exc))
    return results


def plan_renames(results: list[DocumentResult]) -> list[RenameOperation]:
    reserved_by_directory: dict[Path, set[str]] = {}
    operations: list[RenameOperation] = []
    for result in results:
        if result.status != RowStatus.OK or not result.proposed_filename:
            continue
        parent = result.path.parent
        reserved = reserved_by_directory.setdefault(parent, set())
        unique_name = reserve_unique_name(parent, result.proposed_filename, reserved, result.path)
        result.proposed_filename = unique_name
        target = parent / unique_name
        if len(str(target)) > 240:
            result.status = RowStatus.REVIEW
            result.message = "O caminho de destino excede o limite seguro para o Windows."
            continue
        if target.name.casefold() != result.path.name.casefold():
            operations.append(RenameOperation(result.path, target))
    return operations


def write_csv(path: Path, results: list[DocumentResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for result in results:
            writer.writerow(
                {
                    "arquivo_original": result.display_path,
                    "pagina": result.page_number or "",
                    "tipo": result.document_type,
                    "emitente": result.issuer or "",
                    "valor_total": result.total_value or "",
                    "data": result.transaction_date.isoformat() if result.transaction_date else "",
                    "hora": result.transaction_time or "",
                    "nome_proposto": result.proposed_filename,
                    "fonte_da_data": result.date_source or "",
                    "confianca": "" if result.confidence is None else f"{result.confidence:.3f}",
                    "status": result.status.value,
                    "mensagem": result.message or "",
                    "tipo_ia": result.ai_document_type or "",
                    "data_ia": result.ai_transaction_date.isoformat()
                    if result.ai_transaction_date
                    else "",
                    "hora_ia": result.ai_transaction_time or "",
                }
            )


def print_results(results: list[DocumentResult], heading: str) -> None:
    print(heading)
    for result in results:
        destination = result.proposed_filename or "(sem nome proposto)"
        page = f" [página {result.page_number}]" if result.page_number is not None else ""
        print(f"[{result.status.value}] {result.path.name}{page} -> {destination}")
        if result.message:
            print(f"  {result.message}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nfrenamer", description="Leitura local e renomeação segura de notas."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser(
        "scan", help="Lê os arquivos e gera resultados, sem renomear."
    )
    scan_parser.add_argument("folder", type=Path)
    scan_parser.add_argument("--csv", type=Path, dest="csv_path")

    rename_parser = subparsers.add_parser(
        "rename", help="Simula a renomeação; use --apply para aplicar."
    )
    rename_parser.add_argument("folder", type=Path)
    rename_parser.add_argument(
        "--apply", action="store_true", help="Aplica os itens com status ok."
    )
    rename_parser.add_argument("--csv", type=Path, dest="csv_path")

    subparsers.add_parser("undo", help="Desfaz o último lote aplicado.")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "undo":
            log_path, errors, restored = undo_last_batch()
            if log_path is None:
                print(errors[0], file=sys.stderr)
                return 1
            print(f"Arquivos restaurados: {restored}. Log: {log_path}")
            for error in errors:
                print(f"Erro: {error}", file=sys.stderr)
            return 1 if errors else 0

        results = scan_folder(args.folder)
        if args.command == "rename":
            operations = plan_renames(results)
            if not args.apply:
                print_results(results, "Simulação concluída; nenhum arquivo foi movido.")
            elif not operations:
                print_results(results, "Nenhum arquivo elegível para renomear.")
            else:
                log_path, errors = apply_renames(operations)
                print_results(results, f"Renomeações aplicadas: {len(operations) - len(errors)}.")
                print(f"Log para desfazer: {log_path}")
                for error in errors:
                    print(f"Erro: {error}", file=sys.stderr)
        else:
            print_results(results, f"Documentos analisados: {len(results)}.")

        if args.csv_path:
            write_csv(args.csv_path, results)
            print(f"CSV salvo em: {args.csv_path}")
        return 1 if any(result.status == RowStatus.ERROR for result in results) else 0
    except (OSError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
