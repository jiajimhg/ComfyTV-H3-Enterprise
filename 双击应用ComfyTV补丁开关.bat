@echo off
chcp 65001 >nul
title 应用 ComfyTV 补丁开关（无需联网）
cd /d "%~dp0"

echo ============================================================
echo   正在将 ComfyTV 重置为当前纯净原版，并按开关重新写入补丁...
echo   [开关位置：右侧导演工作台 - 外观与补丁，或 comfytv_patches\config.json]
echo   [两个开关全关时，自动还原为 100%% 原作者官方版本且免编译]
echo ============================================================
echo.

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" apply-patches
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
