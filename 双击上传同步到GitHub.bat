@echo off
chcp 65001 >nul
title 一键上传同步修改到 GitHub
cd /d "%~dp0"

echo ============================================================
echo   先合并 GitHub 上的最新改动，再上传本机改动...
echo   [白名单保护：密钥、数据库、模型与输出图绝不会上传或被覆盖]
echo ============================================================
echo.

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" push
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
