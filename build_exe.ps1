pip install pyinstaller
pyinstaller --onefile --name autoci `
  --paths src `
  --add-data "src\autoci\container\templates;autoci\container\templates" `
  --add-data "src\autoci\reporters\templates;autoci\reporters\templates" `
  --collect-all rich `
  --collect-all typer `
  src\autoci\cli.py

Write-Host "`nBuilt standalone executable: dist\autoci.exe" -ForegroundColor Green
.\dist\autoci.exe version
.\dist\autoci.exe doctor