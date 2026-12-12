@echo off
chcp 65001 >nul
title ComfyTV-H3-Enterprise Toolbox
cd /d "%~dp0"

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" menu
exit /b %errorlevel%
