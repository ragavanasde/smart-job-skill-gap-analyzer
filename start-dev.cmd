@echo off
setlocal
chcp 65001 >nul
set "SJSG_REPO_ROOT=%~dp0"
set "SJSG_ISOLATED_E2E=1"
set "SJSG_LAUNCH_ACTION=Start"
if not "%~2"=="" goto :usage
if "%~1"=="" goto :run
if /I "%~1"=="--validate" (
  set "SJSG_LAUNCH_ACTION=Validate"
  goto :run
)
goto :usage
:run
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%SJSG_REPO_ROOT%scripts\dev-launcher.ps1" -Action %SJSG_LAUNCH_ACTION%
exit /b %ERRORLEVEL%
:usage
echo [sjsg-dev] ERROR: Usage: start-dev.cmd [--validate]
exit /b 2
