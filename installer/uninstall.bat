@echo off
title Uninstall Flare
echo.
echo   This removes the Flare app and its shortcuts.
echo.
powershell -NoProfile -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like \"$env:LOCALAPPDATA\Flare\*\" } | Stop-Process -Force"
powershell -NoProfile -Command "Remove-Item -Force ([Environment]::GetFolderPath('Desktop') + '\Flare.lnk'), ([Environment]::GetFolderPath('Programs') + '\Flare.lnk') -ErrorAction SilentlyContinue"
rmdir /s /q "%LOCALAPPDATA%\Flare\app"
rmdir /s /q "%LOCALAPPDATA%\Flare\python"
echo   App removed.
echo.
set /p KEEP="  Also delete your resume, answers and history? (y/N) "
if /i "%KEEP%"=="y" (
  rmdir /s /q "%LOCALAPPDATA%\Flare\data"
  echo   Your data was deleted.
) else (
  echo   Your data was kept in %LOCALAPPDATA%\Flare\data
)
echo.
pause
