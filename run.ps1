# Windows PowerShell: find Python 3 and hand over to launch.py (all the logic lives there).
Set-Location -Path $PSScriptRoot
if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 launch.py @args; exit $LASTEXITCODE }
if (Get-Command python -ErrorAction SilentlyContinue) { & python launch.py @args; exit $LASTEXITCODE }
Write-Host "Python 3.9 or newer is needed: https://www.python.org/downloads/"
exit 1
