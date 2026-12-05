@echo off
chcp 65001 >nul
title 一键从 GitHub 拉取最新更新
cd /d "%~dp0"

echo ============================================================
echo   正在从 GitHub 拉取最新 ComfyTV 与谷歌企业节点...
echo   [白名单保护：密钥、数据库、模型与输出图绝不会上传或被覆盖]
echo ============================================================
echo.

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" pull
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
