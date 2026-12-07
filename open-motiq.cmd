@echo off
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0bridge\start_robodk.ps1" -OpenBrowser %*
exit /b %errorlevel%
