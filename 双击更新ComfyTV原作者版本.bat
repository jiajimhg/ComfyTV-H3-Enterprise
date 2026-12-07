@echo off
chcp 65001 >nul
title 更新原作者 ComfyTV（纯净原版 + 按开关重写补丁）
cd /d "%~dp0"

echo ============================================================
echo   正在拉取原作者 jtydhr88/ComfyTV 最新纯净原版...
echo   [拆镜台 / 助手词库 / 浅色修复 / 自定义工作流已独立，零冲突]
echo   [随后自动按 comfytv_patches\config.json 开关写入保留补丁]
echo ============================================================
echo.

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" upstream
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
