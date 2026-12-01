@echo off
REM ============================================================
REM  One click: build the AltTester players from origin/master.
REM    build_alttester.bat webgl          -> WebGL   (reuses the Addressables cache)
REM    build_alttester.bat android        -> Android APK
REM    build_alttester.bat all            -> Android, then WebGL (default)
REM    build_alttester.bat webgl clean    -> same, every Addressables bundle rebuilt
REM  The desktop shortcuts "Build AltTester - ..." point here.
REM
REM  Source = origin/master on Bitbucket (fetched fresh), built in the dedicated
REM  worktrees under C:\Work, never in the dev checkout. Output:
REM    C:\Work\AltTester Builds\{WebGL,Android}\<version>_<sha>\   (logs in ..\logs\)
REM  The panel's Run dialog lists the new build on its own (newest first).
REM  Takes ~1h per platform; the window stays open at the end.
REM ============================================================
setlocal
cd /d "%~dp0"
set "PLATFORMS=%~1"
if "%PLATFORMS%"=="" set "PLATFORMS=all"
if /i "%PLATFORMS%"=="all" set "PLATFORMS=android,webgl"
set "CACHE=-KeepAddressablesCache"
if /i "%~2"=="clean" set "CACHE="
if not exist "C:\Work\AltTester Builds\logs" mkdir "C:\Work\AltTester Builds\logs"
title Build AltTester - %PLATFORMS% (origin/master)
echo Building %PLATFORMS% from origin/master %CACHE%
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$log = 'C:\Work\AltTester Builds\logs\console_' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log'; Write-Host \"Console log: $log\"; & '%~dp0build_alttester.ps1' -Platforms '%PLATFORMS%'.Split(',') %CACHE% *>&1 | Tee-Object -FilePath $log; exit $LASTEXITCODE"
set "RC=%errorlevel%"
echo.
if "%RC%"=="0" (
    echo BUILD OK - see C:\Work\AltTester Builds\^<Platform^>\ and latest_webgl.txt / latest_android.txt
) else (
    echo BUILD FAILED ^(exit %RC%^) - read the lines above or the console log.
)
pause
endlocal & exit /b %RC%
