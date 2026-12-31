$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $pythonPath)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        throw "Python não foi encontrado. Instale Python 3.11+ e as dependências do projeto."
    }
    $pythonPath = $pythonCommand.Source
}

$versionLine = Get-Content (Join-Path $projectRoot "pyproject.toml") |
    Where-Object { $_ -match '^version\s*=' } |
    Select-Object -First 1
$versionMatch = [regex]::Match($versionLine, '"([^"]+)"')
if (-not $versionMatch.Success) {
    throw "Não foi possível ler a versão em pyproject.toml."
}
$version = $versionMatch.Groups[1].Value

Push-Location $projectRoot
try {
    & $pythonPath -m PyInstaller --clean --noconfirm nfrenamer.spec
    if ($LASTEXITCODE -ne 0) {
        throw 'PyInstaller falhou. Instale as dependências com python -m pip install -e .[build,ocr,ui].'
    }

    $distributionPath = Join-Path $projectRoot "dist\NFRenamer"
    $instructionsPath = Join-Path $distributionPath "INSTRUCOES.txt"
    @"
NF Renamer $version — Windows 64 bits

1. Extraia esta pasta para um local de sua preferência.
2. Dê dois cliques em NFRenamer.exe.

O aplicativo usa OCR local e pode funcionar sem o LM Studio.
Para usar IA, inicie o servidor local do LM Studio e configure o modelo no aplicativo.
Os modelos existentes no computador não são incluídos neste pacote.
"@ | Set-Content -LiteralPath $instructionsPath -Encoding utf8

    $zipPath = Join-Path $projectRoot "dist\NFRenamer-$version-windows-x64.zip"
    if (Test-Path -LiteralPath $zipPath) {
        Remove-Item -LiteralPath $zipPath
    }
    Compress-Archive -Path (Join-Path $distributionPath "*") -DestinationPath $zipPath
    Write-Output "Pacote criado: $zipPath"
}
finally {
    Pop-Location
}
