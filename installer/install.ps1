# Flare one-click installer for Windows.
# Installs a private copy of Python (it doesn't touch any Python you already have),
# the two packages Flare needs, and desktop + Start menu shortcuts. No admin rights needed.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$PyVersion = '3.12.8'
$Src  = Split-Path -Parent $PSScriptRoot
$Root = Join-Path $env:LOCALAPPDATA 'Flare'
$App  = Join-Path $Root 'app'
$Py   = Join-Path $Root 'python'
$PyExe  = Join-Path $Py 'python.exe'
$PywExe = Join-Path $Py 'pythonw.exe'
$Tmp  = Join-Path $env:TEMP 'flare-setup'
$Old  = Join-Path $env:LOCALAPPDATA 'JobOps'     # Flare's old name

function Step($n, $text) { Write-Host ""; Write-Host "  [$n/6] $text" -ForegroundColor Cyan }
function Ok($text)       { Write-Host "        $text" -ForegroundColor DarkGray }

$Host.UI.RawUI.WindowTitle = 'Flare Setup'
Clear-Host
Write-Host ""
Write-Host "   Flare Setup" -ForegroundColor Green
Write-Host "   Free job applications on autopilot." -ForegroundColor DarkGray
Write-Host "   This takes about 2-4 minutes. Keep this window open." -ForegroundColor DarkGray

try {
    New-Item -ItemType Directory -Force -Path $Root, $Tmp | Out-Null

    # Flare used to be called JobOps: carry the old data and Python over, then remove the old app
    if (Test-Path $Old) {
        Write-Host ""; Write-Host "  Moving your JobOps data over to Flare" -ForegroundColor Cyan
        Get-Process pythonw, python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Old\*" } | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
        foreach ($d in 'data', 'python') {
            $from = Join-Path $Old $d; $to = Join-Path $Root $d
            if ((Test-Path $from) -and -not (Test-Path $to)) { Move-Item $from $to -Force; Ok "Moved $d" }
        }
        foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
            Remove-Item (Join-Path $dir 'JobOps.lnk') -Force -ErrorAction SilentlyContinue
        }
        if (-not (Test-Path (Join-Path $Old 'data'))) { Remove-Item $Old -Recurse -Force -ErrorAction SilentlyContinue; Ok 'Removed the old JobOps app' }
    }

    Step 1 'Copying Flare'
    Get-Process pythonw, python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Py*" } | Stop-Process -Force -ErrorAction SilentlyContinue
    $null = robocopy $Src $App /MIR /XD tests .git __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP
    if ($LASTEXITCODE -ge 8) { throw "Copying files failed (robocopy code $LASTEXITCODE)" }
    Ok $App

    Step 2 "Getting Python $PyVersion (about 11 MB, private to Flare)"
    if (-not (Test-Path $PyExe)) {
        $zip = Join-Path $Tmp 'python.zip'
        Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" -OutFile $zip -UseBasicParsing
        Expand-Archive $zip -DestinationPath $Py -Force
        Ok 'Downloaded'
    } else { Ok 'Already installed' }
    # let this Python find installed packages and the Flare app folder
    $pth = Get-ChildItem $Py -Filter 'python*._pth' | Select-Object -First 1
    $lines = @((Get-Content $pth.FullName) | Where-Object { $_ -notmatch '^#?\s*import site' -and $_ -ne '..\app' })
    $lines += 'import site'
    $lines += '..\app'
    Set-Content -Path $pth.FullName -Value $lines -Encoding ASCII

    Step 3 'Installing pip'
    $ErrorActionPreference = 'Continue'      # a missing pip prints to stderr; that's expected here
    & $PyExe -m pip --version *> $null
    $havePip = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = 'Stop'
    if (-not $havePip) {
        $gp = Join-Path $Tmp 'get-pip.py'
        Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile $gp -UseBasicParsing
        & $PyExe $gp --no-warn-script-location -q
        if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
    }
    Ok 'Ready'

    Step 4 'Installing Flare packages (browser control, PDF reader)'
    & $PyExe -m pip install -q --no-warn-script-location --disable-pip-version-check -r (Join-Path $App 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Installing packages failed. Check your internet connection and run the installer again.' }
    Ok 'Done'

    Step 5 'Checking for a browser the bots can drive'
    $edge   = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ }
    $chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ }
    if ($chrome -or $edge) {
        Ok ('Found ' + ($(if ($chrome) { 'Google Chrome' } else { 'Microsoft Edge' })))
    } else {
        Ok 'None found, downloading one for Flare (about 150 MB)...'
        & $PyExe -m playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw 'Downloading the browser failed' }
    }

    Step 6 'Adding Flare to your desktop and Start menu'
    Copy-Item (Join-Path $App 'installer\flare.ico') (Join-Path $Root 'flare.ico') -Force
    $shell = New-Object -ComObject WScript.Shell
    $targets = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))
    foreach ($dir in $targets) {
        $lnk = $shell.CreateShortcut((Join-Path $dir 'Flare.lnk'))
        $lnk.TargetPath = $PywExe
        $lnk.Arguments = '-m jobops'
        $lnk.WorkingDirectory = $App
        $lnk.IconLocation = (Join-Path $Root 'flare.ico')
        $lnk.Description = 'Flare: free job applications on autopilot'
        $lnk.Save()
    }
    # uninstaller
    $un = Join-Path $Root 'Uninstall Flare.bat'
    Copy-Item (Join-Path $App 'installer\uninstall.bat') $un -Force
    Ok 'Desktop shortcut: Flare'

    Remove-Item $Tmp -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "   All set! Flare is opening now." -ForegroundColor Green
    Write-Host "   Next time, double-click Flare on your desktop." -ForegroundColor DarkGray
    Write-Host "   To remove it later: $un" -ForegroundColor DarkGray
    Start-Process -FilePath $PywExe -ArgumentList '-m', 'jobops' -WorkingDirectory $App
    Start-Sleep -Seconds 6
}
catch {
    Write-Host ""
    Write-Host "   Setup didn't finish:" -ForegroundColor Red
    Write-Host "   $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ""
    Write-Host "   Nothing was changed outside $Root. You can run the installer again." -ForegroundColor DarkGray
    Write-Host "   Press Enter to close." -ForegroundColor DarkGray
    [void][Console]::ReadLine()
    exit 1
}
