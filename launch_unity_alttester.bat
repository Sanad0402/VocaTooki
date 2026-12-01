@echo off
REM ============================================================
REM  One click: open a game in the Unity Editor and start it
REM  with AltTester (AltTester Desktop is started too if needed).
REM    launch_unity_alttester.bat vt   -> Voca Tooki  (default)
REM    launch_unity_alttester.bat kl   -> Kideo Land
REM  The desktop shortcuts point here. Same code as the panel's
REM  "Unity + AltTester" button: runner\unity_launcher.py
REM ============================================================
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [ERROR] Virtual environment not found at %PY%
    pause
    exit /b 1
)
set "GAME=%~1"
if "%GAME%"=="" set "GAME=vt"
title Unity + AltTester (%GAME%)
"%PY%" -u -m runner.unity_launcher %GAME%
set "RC=%errorlevel%"
echo.
if "%RC%"=="0" (
    echo This window closes in 15 seconds.
    timeout /t 15 >nul
) else (
    echo Launch did not finish - read the lines above.
    pause
)
endlocal & exit /b %RC%
