@echo off
setlocal
chcp 65001 >nul
set "SJSG_REPO_ROOT=%~dp0"
if not "%~1"=="" goto :usage
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%SJSG_REPO_ROOT%scripts\setup-isolated-e2e.ps1"
exit /b %ERRORLEVEL%
:usage
echo [sjsg-e2e-setup] ERROR: Usage: setup-e2e-environment.cmd
exit /b 2
