@echo off
setlocal
chcp 65001 >nul
set "SJSG_REPO_ROOT=%~dp0"
if not "%~1"=="" goto :usage
if "%SJSG_E2E_FIXTURE_PROFILE%"=="" set "SJSG_E2E_FIXTURE_PROFILE=R13"
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%SJSG_REPO_ROOT%scripts\run-e2e.ps1" -ValidateBackendProfile
if errorlevel 1 exit /b %ERRORLEVEL%
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%SJSG_REPO_ROOT%scripts\run-e2e.ps1" -Fixture "%SJSG_E2E_FIXTURE_PROFILE%" -Suite Full -VerifyLauncherRestart -RunStatic -RunPytest
exit /b %ERRORLEVEL%
:usage
echo [sjsg-e2e] ERROR: Usage: test-all.cmd
exit /b 2
