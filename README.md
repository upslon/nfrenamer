# NF Renamer

Aplicativo local para identificar datas em notas fiscais e comprovantes e propor nomes seguros para os arquivos.

## Estado atual

A Fase 1 entrega uma primeira versão de CLI: leitura de PDF e imagem, extração por regras, CSV, simulação de renomeação e aplicação com log de desfazer. O OCR RapidOCR é opcional; PDFs com texto nativo podem ser analisados sem ele.

## Requisitos

- Python 3.11 ou mais recente.
- Para OCR de imagem e PDF digitalizado: instale o extra `ocr`.
- Para a janela desktop: instale o extra `ui`.

## Instalação de desenvolvimento

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,ocr,ui]"
```

O OCR usa RapidOCR com ONNX Runtime em CPU como configuração segura inicial. Isso mantém o aplicativo funcional sem GPU. A seleção de wheels GPU será tratada depois de validar o runtime CUDA compatível com a RTX 5070 Ti.

## Uso

```powershell
python -m nfrenamer.cli scan "D:\notas" --csv resultado.csv
python -m nfrenamer.cli rename "D:\notas"
python -m nfrenamer.cli rename "D:\notas" --apply
python -m nfrenamer.cli undo
python -m nfrenamer.eval tests/gold
python -m nfrenamer
```

Sem `--apply`, o comando `rename` só mostra a simulação. O programa não sobrescreve arquivos. A aplicação cria um log em `%APPDATA%\NFRenamer\undo` para desfazer o último lote.

PDFs com várias páginas são analisados página por página. Como a divisão automática de PDFs está fora do escopo, eles ficam sinalizados para revisão e não são renomeados automaticamente.

O avaliador espera um `gabarito.csv` dentro da pasta informada, com as colunas `arquivo` e `nome esperado`. A pasta `tests/gold/` e a pasta local `Notas/` ficam fora do Git por poderem conter dados pessoais.

## Licenças das dependências

As dependências diretas atuais são Pydantic (MIT), PyMuPDF (AGPL-3.0 ou licença comercial), RapidOCR (Apache-2.0), ONNX Runtime (MIT) e PySide6 (LGPLv3/GPLv3 ou licença comercial). As licenças do PyMuPDF e do PySide6 precisam ser avaliadas antes de distribuir o aplicativo; para uso fechado ou comercial, podem exigir condições ou licenças adicionais.

\n