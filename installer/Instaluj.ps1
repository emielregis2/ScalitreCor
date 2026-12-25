param([string]$TestRoot)
$ErrorActionPreference = 'Stop'
try {
    $version = '2026.12.25.8c-pre'
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Wymagany Windows x64.' }
    $src = Join-Path $PSScriptRoot 'ScalitreCor'
    if (-not (Test-Path (Join-Path $src 'runtime\pythonw.exe'))) { throw 'Rozpakuj caly ZIP, nie tylko instalator.' }
    if ($TestRoot) { $root = Join-Path $TestRoot 'Apps'; $desktop = Join-Path $TestRoot 'Desktop' }
    else { $root = Join-Path $env:LOCALAPPDATA 'ScalitreCor'; $desktop = [Environment]::GetFolderPath('Desktop') }
    $dest = Join-Path $root $version
    New-Item -ItemType Directory -Force $root,$desktop | Out-Null
    if (Test-Path $dest) {
        if (-not (Test-Path (Join-Path $dest 'Program\liter_gui.py'))) { throw 'Katalog docelowy juz istnieje i jest niekompletny.' }
        Write-Host 'Ta wersja juz istnieje. Nie nadpisuje bazy regul ani ustawien.'
    } else {
        $staging = Join-Path $root ('.install-'+[guid]::NewGuid().ToString('N'))
        Write-Host 'Kopiowanie lokalnego srodowiska Python i programu...'
        Copy-Item -LiteralPath $src -Destination $staging -Recurse
        $exe = Join-Path $staging 'runtime\python.exe'
        & $exe -I -B -c "import tkinter,morfeusz2,numpy,numba; print('Runtime OK')"
        if ($LASTEXITCODE -ne 0) { throw 'Nie udalo sie uruchomic lokalnego Pythona.' }
        Move-Item -LiteralPath $staging -Destination $dest
    }
    $link = Join-Path $desktop 'ScalitreCor.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $s = $shell.CreateShortcut($link)
    $s.TargetPath = Join-Path $dest 'runtime\pythonw.exe'
    $s.Arguments = '-B "'+(Join-Path $dest 'Program\liter_gui.py')+'"'
    $s.WorkingDirectory = Join-Path $dest 'Program'
    $s.IconLocation = (Join-Path $dest 'Program\scalitre.ico')+',0'
    $s.Description = 'ScalitreCor '+$version
    $s.Save()
    Write-Host ('Zainstalowano: '+$dest)
    Write-Host ('Skrot: '+$link)
    Write-Host 'SCAL, ROZDZIEL i diagnostyka dzialaja bez modelu AI.'
    exit 0
} catch { Write-Host $_.Exception.Message -ForegroundColor Red; exit 1 }
