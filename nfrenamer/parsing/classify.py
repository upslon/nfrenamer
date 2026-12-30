"""Conservative document type classification based on visible text."""

from __future__ import annotations

import unicodedata


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(char for char in normalized if not unicodedata.combining(char)).casefold()


def classify_document(text: str) -> str:
    folded = _fold(text)
    if "ticket" in folded and "estacionamento" in folded:
        return "ticket_estacionamento"
    if "correios" in folded or "objeto postado" in folded:
        return "correios"
    if "comprovante" in folded and any(term in folded for term in ("cartao", "credito", "debito")):
        return "comprovante_cartao"
    if "comanda" in folded:
        return "comanda"
    if "orcamento" in folded and ("sem valor fiscal" in folded or "orcamento" in folded):
        return "orcamento_sem_valor_fiscal"
    if "danfe" in folded or "natureza da operacao" in folded or "chave de acesso" in folded:
        return "danfe"
    if "nfc-e" in folded or "nfce" in folded or "cupom" in folded:
        return "nfce_cupom"
    if "recibo" in folded:
        return "recibo_manuscrito"
    return "outro_nao_fiscal"
