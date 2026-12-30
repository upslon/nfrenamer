# AGENTS.md — NF Renamer (nome provisório)

Aplicativo desktop para **Windows 11** que lê notas fiscais e comprovantes (imagens e PDFs) com **OCR local e IA local open source**, mostra uma **tabela com o que foi extraído de cada arquivo** e **renomeia os arquivos** pela data e hora da transação, no formato `YYYYMMDD-HHMM`.

Idioma da interface: **pt-BR**. Código, commits, docstrings e nomes de variáveis: **inglês**.

---

## 1. Ambiente do usuário

- Windows 11. Caminhos com espaços e acentos são comuns (ex.: `Colônia Turma Da Mônica.pdf`). Tudo em UTF-8.
- GPU: **NVIDIA RTX 5070 Ti, 16 GB de VRAM** (arquitetura Blackwell). Wheels de CUDA/PyTorch/onnxruntime precisam suportar essa GPU (CUDA 12.8 ou superior). **Verifique antes de fixar versões.** O OCR deve funcionar em CPU como fallback, e o app nunca pode depender de GPU para abrir.
- O usuário usa o **LM Studio** e seus modelos ficam em `E:\AI\LM_STUDIO\MODELS`. O app deve reaproveitá-los (sem baixar de novo) e usar o **LM Studio como backend principal**. Outras pastas e formatos (Ollama, GGUF soltos, cache do Hugging Face) também devem ser aceitos. Ver seção 7.

## 2. Princípios inegociáveis

1. **Cada arquivo (ou página) é um documento independente.** Nunca assumir que arquivos vizinhos têm a mesma data.
2. **Nunca perder dados.** Dry-run por padrão, nunca sobrescrever arquivo existente, sempre gravar log de desfazer.
3. **Tudo local.** Nenhuma chamada de rede para OCR ou IA, exceto `localhost`. Sem telemetria.
4. **Na dúvida, marcar "revisar".** Um nome errado apresentado com confiança é pior do que um item sinalizado.
5. **Pastas de modelos são somente leitura.** O app nunca move, apaga, converte nem altera arquivos de modelos.
6. **Dados pessoais:** notas fiscais contêm CPF, endereço e cartão (final). Não logar texto OCR completo em arquivos de log por padrão, e manter fixtures reais fora do git (ver seção 10).

## 3. Stack

| Parte | Escolha |
|---|---|
| Linguagem | Python 3.11+ |
| Interface | PySide6 |
| PDF | PyMuPDF (texto nativo e rasterização) |
| Imagem | OpenCV + Pillow |
| OCR principal | RapidOCR (onnxruntime) |
| OCR reserva | Tesseract (`por`), opcional |
| IA local (fallback) | cliente HTTP para backends locais (ver seção 7) |
| Modelos de dados | pydantic v2 |
| Config | TOML (`tomllib` para ler, `tomli-w` para gravar) |
| Testes / lint | pytest, ruff, mypy (modo razoável) |
| Empacotamento | PyInstaller + instalador Inno Setup |

## 4. Estrutura sugerida

```
nfrenamer/
  core/        # modelos pydantic, pipeline, cache por hash
  ingest/      # varredura de pasta, PDFs, rasterização, pré-processamento
  ocr/         # engines (rapidocr, tesseract) atrás de uma interface comum
  parsing/     # classificação de documento e extração de data/hora
  llm/         # backends locais, descoberta de modelos, prompts, validação
  renamer/     # template, colisões, aplicar, desfazer
  ui/          # janelas, tabela, preview, configurações
  cli.py
tests/
  unit/
  fixtures/    # textos OCR sintéticos (versionados)
  gold/        # imagens reais + gabarito (NÃO versionado)
```

## 5. Pipeline

1. **Ingest:** lista JPG/PNG/WEBP/TIFF/PDF. Cada página de PDF vira um documento.
2. **PDF:** tentar texto nativo primeiro. Se vier vazio ou muito curto, rasterizar (200–300 dpi) e usar OCR.
3. **Pré-processamento (imagens):** escala de cinza, correção de inclinação, upscale se a menor dimensão for pequena, binarização adaptativa. Cupom térmico é uma tira longa e estreita: recortar margens brancas. Se o resultado ficar pior, tentar também a imagem original e escolher pela confiança do OCR.
4. **OCR:** retornar texto, caixas e confiança por linha.
5. **Classificação do documento** (ver 6.1) e **extração de data/hora** (ver 6.2) por regras.
6. **Fallback com IA local** apenas quando a confiança for baixa ou não houver data (ver seção 8).
7. **Proposta de nome** pelo template, com status `ok`, `revisar` ou `ignorar`.
8. Resultados em **cache por SHA-256 do arquivo** para não reprocessar.

## 6. Regras de extração

### 6.1 Tipos de documento

`nfce_cupom` (cupom térmico NFC-e), `danfe` (A4), `comanda` (conferência de mesa, sem valor fiscal), `comprovante_cartao`, `ticket_estacionamento`, `recibo_manuscrito`, `orcamento_sem_valor_fiscal`, `correios`, `outro_nao_fiscal` (ex.: receita médica, guia interna). Itens `outro_nao_fiscal` recebem status `ignorar?` e **não são renomeados sem confirmação** do usuário.

### 6.2 Prioridade da data/hora (a primeira que existir vence)

1. Data/hora de **autorização / protocolo** (`Protocolo de Autorização ... 10/04/2026 08:54`, `Data de autorização`, `Prot. Autor.: ... 2026-04-30T20:45:05-03:00`).
2. `Emis:` / `Emissão` **com hora** (`Emis:30:04:2026 20:45:04`, `NFC-e 000300415 Serie 052 25/03/2026 19:14:51`).
3. Linha do cupom `DD/MM/AAAA - HH:MM:SS - Cupom`.
4. **DANFE:** `DATA DA EMISSÃO` + `HORA DA SAÍDA/ENTRADA`.
5. **Comprovante de cartão / ticket de estacionamento:** horário do **pagamento** (não o da entrada).
6. `Data` / `Data/Hora` genérico (comanda, orçamento interno).
7. Só data encontrada: usar `HHMM = 0000` e status `revisar`.
8. Nada encontrado: status `revisar`, nome proposto vazio.

### 6.3 Normalização e validação

- Formatos a aceitar: `DD/MM/AAAA`, `DD/MM/AA`, `D/M/AAAA`, ISO 8601 com fuso, separadores `:` ou `-` no lugar de `/` (`30:04:2026`), mês abreviado em português (`16/Mai`).
- Corrigir confusões comuns do OCR **somente dentro de campos numéricos de data/hora**: `O→0`, `l/I→1`, `S→5`, `B→8`.
- A linha pode ser quebrada pelo OCR (`... 25/03/2026 19:14:` na linha de cima e `51` na de baixo): juntar linhas vizinhas antes do regex.
- Validar: data real de calendário, hora 00–23 e minuto 00–59, ano plausível (2000 até hoje + 1 dia). Fora disso, descartar o candidato.
- Se houver vários candidatos de prioridades diferentes e eles divergirem por **mais de 1 dia**, usar o de maior prioridade e marcar `revisar`.
- Ignorar datas de vencimento de parcelas, data de impressão (`Data/Hora Impressão`), validade e "Impresso em".

### 6.4 Template de nome

- Padrão: `{YYYY}{MM}{DD}-{HH}{mm}` + extensão original em minúsculas. Exemplo: `20260430-2045.jpg`.
- Configurável pelo usuário, com sufixos opcionais como `_{emitente}` e `_{valor}`.
- **Colisão:** `-2`, `-3`... antes da extensão. Nunca sobrescrever, nem mesmo se o conteúdo for idêntico.
- Remover caracteres inválidos do Windows (`<>:"/\|?*`), respeitar nomes reservados e o limite de caminho.
- Comparar nomes sem diferenciar maiúsculas de minúsculas (NTFS).

## 7. Biblioteca de modelos locais (requisito)

O usuário já tem modelos baixados e **não quer baixar de novo**. Implementar:

**Configurações → Biblioteca de modelos**
- Lista de **pastas de modelos** (adicionar, remover, reanalisar). Persistida na config.
- **Pasta padrão já configurada na primeira execução:** `E:\AI\LM_STUDIO\MODELS` (se existir no disco). O usuário pode trocá-la ou adicionar outras.
- Sugestões de outras pastas conhecidas, só se existirem no disco: LM Studio no local padrão (`%USERPROFILE%\.lmstudio\models` e `%USERPROFILE%\.cache\lm-studio\models`), pasta do Ollama (`%USERPROFILE%\.ollama\models` ou a definida em `OLLAMA_MODELS`), cache do Hugging Face (`%USERPROFILE%\.cache\huggingface\hub`).
- Varredura em segundo plano, com barra de progresso, sem travar a UI.
- Formatos reconhecidos:
  - **GGUF** (`*.gguf`). Detectar arquivos de projetor de visão (`mmproj*.gguf`) e **parear** com o modelo de linguagem da mesma pasta ou do mesmo repositório.
  - **Layout do LM Studio:** `<pasta raiz>\<publicador>\<modelo>\<arquivo>.gguf`, com o `mmproj` de visão (quando existir) na mesma pasta do modelo. Mostrar na tabela como `publicador/modelo`. Se a estrutura real for diferente, varrer recursivamente e parear pela pasta.
  - **Ollama:** ler `manifests/` para mapear nome:tag para os *blobs* (que têm nome de hash). Mostrar o nome amigável.
  - **Hugging Face** (pastas com `config.json` e `*.safetensors`): listar e marcar se o backend escolhido suporta.
- Tabela de modelos: nome, formato, tamanho em disco, quantização (quando der para ler), **suporta visão (sim/não)**, **cabe nos 16 GB de VRAM (estimativa)**, origem (pasta), backend compatível.
- Botão **"Testar modelo"**: roda uma imagem de exemplo embutida e mostra o JSON retornado e o tempo.
- Escolha do modelo padrão, com campo separado para o modelo de fallback e para os parâmetros (temperatura, tamanho máximo da imagem, timeout).

**Backends (interface `LLMBackend`, intercambiáveis):**
1. **LM Studio (backend padrão).** Servidor local compatível com OpenAI, por padrão em `http://localhost:1234/v1` (endereço configurável).
   - Listar os modelos via `GET /v1/models` e cruzar com a varredura de disco (o que está carregado x o que só está baixado).
   - Enviar imagens em `POST /v1/chat/completions` como `image_url` com data URI base64.
   - Se o servidor não responder, mostrar aviso claro ("Inicie o servidor local do LM Studio") e oferecer o botão **Tentar novamente**. Se o CLI `lms` for encontrado, oferecer iniciar o servidor por ele (`lms server start`); o caminho do `lms` é configurável e a funcionalidade é opcional. Confirmar os comandos na versão instalada.
   - O LM Studio pode carregar o modelo sob demanda na primeira requisição (carregamento *just-in-time*, se ativado nas configurações dele). Usar **timeout longo na primeira chamada** e mostrar "Carregando modelo...".
   - **A VRAM é compartilhada** com o que o usuário já tiver carregado no LM Studio (16 GB no total). Se a requisição falhar por falta de memória, explicar o motivo e sugerir descarregar o outro modelo. Opção "Descarregar modelo ao terminar o lote" (padrão: desligada).
2. **Ollama** (API HTTP local). Listar via `/api/tags`. Se o usuário apontar uma pasta de modelos própria, permitir iniciar `ollama serve` com `OLLAMA_MODELS` apontando para ela.
3. **Outro servidor compatível com OpenAI em localhost** (llama-server do llama.cpp, vLLM): endereço e porta configuráveis, mesma implementação do item 1.
4. **llama.cpp direto:** o app inicia `llama-server.exe` (caminho do executável configurável) com o GGUF escolhido e o `--mmproj` pareado, espera ficar pronto, usa e encerra ao sair. Permite usar GGUF soltos em qualquer pasta. Avisar se o LM Studio estiver com um modelo grande carregado ao mesmo tempo (disputa de VRAM).

Regras:
- Nunca hardcodar nomes de modelos. O app funciona com qualquer modelo de visão que o usuário apontar.
- Sem modelo configurado, o app funciona **só com OCR + regras**, normalmente, sem erros.
- Mostrar claramente na UI qual backend e modelo estão ativos e se a GPU está sendo usada.
- A estimativa de VRAM é só um aviso (tamanho do arquivo + margem); nunca bloqueia o uso.

## 8. Fallback com IA local

- Acionar só quando: sem data válida, confiança do OCR abaixo do limite configurável, ou candidatos conflitantes. Há também a opção "Reanalisar com IA" por linha.
- Enviar a imagem reduzida (lado maior configurável, padrão ~1600 px). Temperatura 0. Uma requisição por vez.
- Pedir **somente JSON** com este esquema: `tipo_documento`, `emitente`, `data` (`AAAA-MM-DD`), `hora` (`HH:MM` ou `null`), `valor_total`, `de_onde_veio_a_data` (texto curto, ex.: "protocolo de autorização"), `legivel` (bool).
- Prompt em pt-BR, instruindo a **não inventar**: se a data ou a hora não estiver visível, retornar `null`.
- Validar o JSON com pydantic e passar a data pelas mesmas validações de 6.3. Resposta inválida: repetir uma vez e depois marcar `revisar`.
- **Nunca confiar cegamente.** Mostrar na tabela a data do OCR/regras e a da IA lado a lado quando divergirem, e marcar `revisar`.

## 9. Interface

- **Tabela principal:** arquivo original, tipo, emitente, valor, data, hora, nome proposto, fonte da data (regra/IA), confiança, status. Células de data, hora e nome **editáveis**. Ordenação e filtro (inclusive "precisa de revisão").
- **Preview** ao lado, com zoom e rolagem (cupons são compridos). Destacar na imagem a região de onde a data foi lida, quando houver caixas.
- Botões: Abrir pasta, Processar, Reanalisar com IA (linha selecionada), **Aplicar renomeação**, **Desfazer último lote**, Exportar CSV.
- Barra de progresso com cancelamento. Processamento em threads, sem congelar a UI.
- Aplicar renomeação mostra primeiro um **resumo (dry-run)** e pede confirmação. Itens `revisar` e `ignorar?` ficam de fora até serem confirmados.
- Interface acessível por teclado e com tema claro/escuro seguindo o sistema.

## 10. Config, logs, testes

**Caminhos:** `%APPDATA%\NFRenamer\config.toml`, `%APPDATA%\NFRenamer\undo\AAAAMMDD-HHMMSS.json` (nome antigo, nome novo, hash), `%APPDATA%\NFRenamer\cache\`.

**Valores padrão da config na primeira execução** (TOML; usar strings literais com aspas simples para os caminhos do Windows):

```toml
[llm]
backend = "lmstudio"
lmstudio_url = "http://localhost:1234/v1"
model_folders = ['E:\AI\LM_STUDIO\MODELS']
unload_after_batch = false
first_call_timeout_s = 300
```

**Desfazer:** restaura os nomes originais a partir do último log e recusa restaurar se o destino já existir, avisando o usuário.

**Testes unitários (obrigatórios):** parser de data com textos de OCR sintéticos, incluindo estes casos reais:
- `10/04/2026 - 08:26:00 - Cupom: 00631352` → `20260410-0826`
- `Emis:30:04:2026 20:45:04` → `20260430-2045`
- `NFC-e 000300415 Serie 052 25/03/2026 19:14:` + linha seguinte `51` → `20260325-1914`
- `DATA: 11/03/2026 18:48:38` (orçamento interno) → `20260311-1848`
- DANFE com `DATA DA EMISSÃO 28/04/2026` e `HORA DA SAÍDA 12:12:43` → `20260428-1212`
- Ticket com entrada às 20:29 e pagamento às 23:14 → usar **23:14**
- Só data manuscrita `18/05/26` → `20260518-0000` e status `revisar`
- Colisão de dois arquivos no mesmo minuto → `-2` no segundo

**Conjunto de avaliação (gold):** pasta `tests/gold/` com imagens reais e um `gabarito.csv` (arquivo, nome esperado). **Está no `.gitignore`** porque contém dados pessoais. Um script `python -m nfrenamer.eval tests/gold` imprime:
- acerto exato (%),
- taxa de revisão (%),
- **erros confiantes** (nome errado sem status `revisar`), que devem tender a zero.

Rodar `pytest` e `ruff` antes de dar qualquer tarefa por concluída.

## 11. Comandos

```
python -m venv .venv && .venv\Scripts\activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
python -m nfrenamer.cli scan "D:\notas" --csv resultado.csv          # só lê e gera a tabela
python -m nfrenamer.cli rename "D:\notas" --apply                     # sem --apply é dry-run
python -m nfrenamer.eval tests/gold
python -m nfrenamer                                                   # abre a interface
```

## 12. Fases e critérios de aceite

1. **MVP em CLI:** varrer pasta, OCR, regras de data, CSV, dry-run e `--apply` com log de desfazer. *Aceite:* testes unitários passando e script de avaliação funcionando.
2. **Motor de regras completo** (seção 6) com todos os casos de teste listados.
3. **Interface** com tabela editável, preview, aplicar e desfazer.
4. **Biblioteca de modelos + fallback com IA** (seções 7 e 8), começando pelo backend **LM Studio** (padrão do usuário, pasta `E:\AI\LM_STUDIO\MODELS`); depois Ollama e llama.cpp direto.
5. **Acabamento:** template configurável, cache, empacotamento com PyInstaller e instalador.

Em cada fase: PR pequeno, testes novos, README atualizado.

## 13. Convenções de código

- Type hints em tudo, `pathlib` para caminhos, sem estado global, `logging` em vez de `print`.
- Operações de arquivo tratam: arquivo em uso/bloqueado, permissão negada, caminho longo, disco removido. Erro em um arquivo **não derruba o lote**; vira status `erro` na linha.
- Mensagens de erro para o usuário em pt-BR, claras e acionáveis.
- Sem dependências com licença que impeça uso pessoal; preferir MIT/Apache/BSD. Documentar licenças no README.

## 14. Fora do escopo (v1)

Nuvem de qualquer tipo, banco de dados, divisão automática de PDFs com várias notas, categorização contábil, integração com sistemas fiscais.
