$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 server.py }
elseif (Get-Command python -ErrorAction SilentlyContinue) { & python server.py }
else { throw 'Instala Python 3.10 o superior y agregalo al PATH.' }
