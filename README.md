# NF Renamer

Aplicativo local para identificar datas em notas fiscais e comprovantes e propor nomes seguros para os arquivos.

## Estado atual

A versão 0.2.0 inclui a interface desktop, leitura de documentos com OCR local, regras de data e hora, revisão manual, renomeação segura com desfazer, fallback de IA pelo LM Studio e biblioteca de modelos locais. Também está disponível o pacote portátil para Windows, que abre sem Python ou terminal.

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

## Pacote portátil para Windows

Para criar uma versão que abre com duplo clique, instale as dependências de empacotamento com python -m pip install -e ".[build,ocr,ui]" e execute build_windows.ps1 no PowerShell.

O processo gera dist/NFRenamer-<versão>-windows-x64.zip. Extraia o ZIP e abra NFRenamer.exe; não é necessário instalar Python nem usar terminal para executar o aplicativo. O pacote contém o OCR local, mas não inclui os modelos baixados do LM Studio. Para usar IA, o servidor local do LM Studio precisa estar iniciado.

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

## IA local com LM Studio

Na interface, abra **Configurar IA local** para escolher o modelo padrão e o modelo de fallback. Use **Buscar modelos carregados** para consultar o servidor local do LM Studio, normalmente em `http://localhost:1234/v1`. O modelo de fallback precisa aceitar imagens. O programa só se conecta a endereços locais (`localhost`, `127.0.0.1` ou `::1`) e não envia documentos para a internet.

O fallback roda em segundo plano quando as regras não encontram uma data, a confiança do OCR fica abaixo do limite configurado ou as datas encontradas entram em conflito. **Reanalisar com IA** roda o modelo para a linha selecionada. A sugestão fica na tabela e continua exigindo conferência e confirmação antes de qualquer renomeação. Sem modelo configurado, o aplicativo usa apenas OCR e regras.

As configurações ficam em `%APPDATA%\NFRenamer\config.toml`. A resposta da IA é validada; em caso de divergência, os campos de regras e de IA permanecem visíveis lado a lado e a linha fica em revisão.

## Biblioteca de modelos

O botão **Biblioteca de modelos** permite adicionar, remover e reanalisar pastas em segundo plano. A varredura é somente de leitura: reconhece GGUF, pareia arquivos `mmproj` na mesma pasta do modelo, lê os manifests e blobs do Ollama e identifica checkpoints Hugging Face com `config.json` e `*.safetensors`. Também oferece pastas conhecidas que já existirem neste computador.

A tabela mostra tamanho, quantização quando disponível, suporte a visão, compatibilidade do backend, se o modelo aparece carregado no LM Studio e uma estimativa de VRAM baseada no tamanho em disco com margem de 25%. A estimativa é apenas informativa. No Windows, checkpoints safetensors são listados, mas não são marcados como compatíveis com o backend LM Studio escolhido; para o backend atual, use um GGUF. **Testar modelo** envia um cupom fictício ao modelo configurado no servidor local e mostra o JSON e o tempo.

O avaliador espera um `gabarito.csv` dentro da pasta informada, com as colunas `arquivo` e `nome esperado`. A pasta `tests/gold/` e a pasta local `Notas/` ficam fora do Git por poderem conter dados pessoais.

## Licenças das dependências

As dependências diretas atuais são Pydantic (MIT), PyMuPDF (AGPL-3.0 ou licença comercial), RapidOCR (Apache-2.0), ONNX Runtime (MIT) e PySide6 (LGPLv3/GPLv3 ou licença comercial). As licenças do PyMuPDF e do PySide6 precisam ser avaliadas antes de distribuir o aplicativo; para uso fechado ou comercial, podem exigir condições ou licenças adicionais.

\n
