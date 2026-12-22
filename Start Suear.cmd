@echo off
setlocal
title Krakron - Suear M3
if not exist "%~dp0suear.py" goto extract
if not exist "%~dp0viewer.html" goto extract
if exist "%LocalAppData%\Programs\Python\Python310\python.exe" (
    "%LocalAppData%\Programs\Python\Python310\python.exe" -I -B "%~dp0suear.py"
) else (
    where.exe py.exe >nul 2>nul
    if errorlevel 1 (
        python.exe -I -B "%~dp0suear.py"
    ) else (
        py.exe -3 -I -B "%~dp0suear.py"
    )
)
if not errorlevel 1 exit /b 0
echo.
echo The viewer could not start. Check that Python 3.10 or later is installed.
echo Keep the error message above for troubleshooting.
pause
exit /b 1
:extract
echo Right-click the ZIP file, choose Extract All and start again from the extracted folder.
pause
exit /b 1
