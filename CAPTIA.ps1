[CmdletBinding()]
param([ValidateSet('Start','Validate','Package','Check','Update')][string]$Action = 'Check',
      [string[]]$ConnectArguments, [switch]$EnableWab, [switch]$EnableOllama)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if ($Action -eq 'Start') {
        & .\ENCENDER-CAPTIA.ps1 -ConnectArguments $ConnectArguments -EnableWab:$EnableWab -EnableOllama:$EnableOllama
        return
    }
    if ($Action -eq 'Check') {
        git fetch origin main
        if ($LASTEXITCODE) { throw 'No se pudo consultar origin/main' }
        git log --oneline HEAD..FETCH_HEAD
        if ($LASTEXITCODE) { throw 'No se pudo comparar la version' }
        return
    }
    $head = git rev-parse HEAD
    if ($LASTEXITCODE) { throw 'Se requiere el repositorio CAPTIA' }
    if ($Action -eq 'Package') {
        $changes = git status --porcelain
        if ($LASTEXITCODE -or $changes) { throw 'Se requiere una rama limpia' }
    }
    python scripts/test_update_runtime.py
    if ($LASTEXITCODE) { throw 'Fallo la prueba de reversion' }
    python scripts/validate_captia6.py
    if ($LASTEXITCODE) { throw 'Validacion fallida' }
    if ($Action -eq 'Update') {
        python -B scripts/update_runtime.py
        if ($LASTEXITCODE) { throw 'Actualizacion fallida. Revisar el estado del supervisor.' }
        return
    }
    if ($Action -eq 'Package') {
        $dest = Join-Path $env:LOCALAPPDATA 'CAPTIA\Candidates'
        New-Item -Type Directory -Force -Path $dest | Out-Null
        $zip = Join-Path $dest "CAPTIA-6.0-$head.zip"
        if (Test-Path -LiteralPath $zip) { throw 'El paquete ya existe' }
        git archive --format=zip --output=$zip $head
        if ($LASTEXITCODE) { throw 'Error al empaquetar' }
        Get-FileHash -Algorithm SHA256 -LiteralPath $zip | Format-List
    }
} finally { Pop-Location }
