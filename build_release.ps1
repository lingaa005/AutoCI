$ErrorActionPreference = "Stop"

$venvPy = Join-Path $PWD ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    throw ".venv\Scripts\python.exe not found. Run from E:\playground\autoci with .venv created."
}

Write-Host "=== Step 1: Building versioned dist\autoci.exe (v1.0.0) from .venv ===" -ForegroundColor Cyan
& $venvPy -m pip install -q pyinstaller
& $venvPy -m PyInstaller --clean --noconfirm --onefile --name autoci `
  --paths src `
  --version-file version_info.txt `
  --add-data "src\autoci\container\templates;autoci\container\templates" `
  --add-data "src\autoci\reporters\templates;autoci\reporters\templates" `
  --collect-all rich `
  --collect-all typer `
  src\autoci\cli.py

if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

.\dist\autoci.exe version
if ($LASTEXITCODE -ne 0) { throw "autoci.exe verification failed." }

Write-Host "`n=== Step 2: Building dist\AutoCI-1.0.0-Setup.msi ===" -ForegroundColor Cyan
$env:Path = "$env:USERPROFILE\.dotnet\tools;" + [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")

$wixVer = (wix --version 2>$null)
if (-not $wixVer -or $wixVer -match "^7\.") {
    Write-Host "Switching WiX Toolset to v5.0.2..." -ForegroundColor Yellow
    dotnet tool uninstall --global wix 2>$null | Out-Null
    dotnet tool install --global wix --version 5.0.2
    if ($LASTEXITCODE -ne 0) { throw "Failed to install WiX v5.0.2." }
}

wix --version
wix extension add -g WixToolset.UI.wixext/5.0.2 2>$null
wix build installer\AutoCI.wxs -ext WixToolset.UI.wixext -arch x64 -o dist\AutoCI-1.0.0-Setup.msi
if ($LASTEXITCODE -ne 0) { throw "WiX MSI build failed." }

Write-Host "`nRelease build complete!" -ForegroundColor Green
Get-ChildItem dist\autoci.exe, dist\AutoCI-1.0.0-Setup.msi | Format-Table Name, Length, LastWriteTime