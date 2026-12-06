@echo off
chcp 65001 >nul
title 一键安全升级本机 ComfyUI 本体与前端包
cd /d "%~dp0"

echo ============================================================
echo   正在安全升级本机 ComfyUI 官方本体与前端包...
echo   [自动保护：ComfyTV 定制插件 / 谷歌节点 / 模型 / 工作流 / CUDA PyTorch]
echo   [注意：升级前请先关闭正在运行的 ComfyUI 控制台窗口]
echo ============================================================
echo.

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" comfyui
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
