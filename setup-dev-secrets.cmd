@echo off
setlocal
chcp 65001 >nul
set "SJSG_REPO_ROOT=%~dp0"
if not "%~1"=="" goto :usage
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SJSG_REPO_ROOT%scripts\dev-secrets.ps1" -Action Setup -Scope All
exit /b %ERRORLEVEL%
:usage
echo [sjsg-secrets] ERROR: Usage: setup-dev-secrets.cmd
exit /b 2
