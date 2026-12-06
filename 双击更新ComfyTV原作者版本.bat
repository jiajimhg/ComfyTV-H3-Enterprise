@echo off
chcp 65001 >nul
title 更新原作者 ComfyTV（保留我的定制）
cd /d "%~dp0"

echo ============================================================
echo   正在把原作者 jtydhr88/ComfyTV 的最新版合并进你的定制版...
echo   [你的谷歌节点、自适应比例、攒图攒片、导演拆镜台等改动全部保留]
echo   [遇到你和原作者改了同一处代码时会自动撤回，不会覆盖任何一边]
echo ============================================================
echo.

set "PY=%~dp0python_embeded\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0git_sync.py" upstream
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
