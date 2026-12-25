param([string]$TestRoot)
$ErrorActionPreference = 'Stop'
try {
    $version = '2026.12.25.8f-pre'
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
        # Preserve the existing editable dictionary from a previous installation.
        $oldDb = $null
        $oldLink = Join-Path $desktop 'ScalitreCor.lnk'
        if (Test-Path -LiteralPath $oldLink) {
            $oldShortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($oldLink)
            $oldWork = $oldShortcut.WorkingDirectory
            if ($oldWork -and $oldWork.StartsWith($root + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
                $candidate = Join-Path $oldWork 'baza_regul.json'
                if (Test-Path -LiteralPath $candidate -PathType Leaf) { $oldDb = $candidate }
            }
        }
        if (-not $oldDb) {
            $previous = Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -match '^\d{4}\.\d{2}\.\d{2}\.[0-9]+[a-z]*-pre$' -and $_.FullName -ne $dest } | Sort-Object LastWriteTime -Descending
            foreach ($prev in $previous) {
                $candidate = Join-Path $prev.FullName 'Program\baza_regul.json'
                if (Test-Path -LiteralPath $candidate -PathType Leaf) { $oldDb = $candidate; break }
            }
        }
        if ($oldDb) {
            Push-Location (Join-Path $staging 'Program')
            try {
                & $exe -B -c "import sys,baza_regul; baza_regul.load(sys.argv[1]); print('Previous dictionary OK')" $oldDb
                if ($LASTEXITCODE -ne 0) { throw 'Niepoprawna dotychczasowa baza regul. Poprzednia wersja pozostaje bez zmian.' }
            } finally { Pop-Location }
            Copy-Item -LiteralPath $oldDb -Destination (Join-Path $staging 'Program\baza_regul.json') -Force
            Write-Host 'Zachowano dotychczasowa baze regul i historie.'
        }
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
