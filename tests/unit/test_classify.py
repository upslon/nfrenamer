from nfrenamer.parsing.classify import classify_document


def test_generic_cupom_is_classified_as_nfce() -> None:
    assert classify_document("CUPOM: 00631352") == "nfce_cupom"


def test_non_fiscal_document_is_conservatively_classified() -> None:
    assert classify_document("Receita médica para uso interno") == "outro_nao_fiscal"


def test_supported_document_types_are_distinguished() -> None:
    examples = {
        "DANFE e chave de acesso": "danfe",
        "Comanda mesa 12": "comanda",
        "Comprovante de pagamento crédito": "comprovante_cartao",
        "Ticket de estacionamento": "ticket_estacionamento",
        "Recibo": "recibo_manuscrito",
        "Orçamento interno": "orcamento_sem_valor_fiscal",
        "Correios - objeto postado": "correios",
    }

    for text, expected in examples.items():
        assert classify_document(text) == expected
