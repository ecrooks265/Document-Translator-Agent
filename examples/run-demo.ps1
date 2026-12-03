# Starts the Streamlit app for the document-translation demo (Windows PowerShell).
#
#   powershell -ExecutionPolicy Bypass -File examples\run-demo.ps1
#   powershell -ExecutionPolicy Bypass -File examples\run-demo.ps1 -WithTranslatorService
#
# The Gemini key is read without echoing it, so it never appears in a recording.
param([switch]$WithTranslatorService)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment .venv ..."
    py -3 -m venv .venv
}
$py = Join-Path $root ".venv\Scripts\python.exe"
Write-Host "Installing requirements (first run takes a minute) ..."
& $py -m pip install -q --upgrade pip
& $py -m pip install -q -r streamlit\requirements.txt
if ($WithTranslatorService) { & $py -m pip install -q -r Docker-NLP\requirements.txt }

if (-not $env:GOOGLE_API_KEY) {
    $secure = Read-Host "Gemini API key (input hidden)" -AsSecureString
    $env:GOOGLE_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
}

# Flash-Lite has a much larger free-tier daily quota than Flash; set $env:TRANSLATE_MODEL to override
if (-not $env:TRANSLATE_MODEL) { $env:TRANSLATE_MODEL = "gemini-3.5-flash-lite" }

if ($WithTranslatorService) {
    Write-Host "Starting the translator MCP service on http://localhost:8080/sse ..."
    Start-Process -FilePath $py -ArgumentList "app.py" -WorkingDirectory (Join-Path $root "Docker-NLP") -WindowStyle Minimized
    $env:TRANSLATOR_URL = "http://localhost:8080/sse"
    Start-Sleep -Seconds 4
}

Set-Location (Join-Path $root "streamlit")
& $py -m streamlit run app.py --server.port 8501
