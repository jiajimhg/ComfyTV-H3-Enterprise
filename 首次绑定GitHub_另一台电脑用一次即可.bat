@echo off
chcp 65001 >nul
title 首次绑定 GitHub 同步仓库（另一台电脑只需运行一次）
cd /d "%~dp0"

echo ============================================================
echo   正在将当前 ComfyUI_H3 目录绑定至你的公开 GitHub 仓库：
echo   https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git
echo   （本机密钥 google_enterprise_config.json、模型与个人数据完全保留不覆盖）
echo ============================================================
echo.

if not exist ".git" (
    git init -b main
)
git remote remove origin >nul 2>&1
git remote add origin https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git

echo [1/2] 正在从 GitHub 下载最新插件与前端包...
git fetch origin main
if %errorlevel% neq 0 (
    echo [错误] 连接 GitHub 失败，请确认已开启网络代理或检查网络连接后重试。
    pause
    exit /b 1
)

echo [2/2] 正在覆盖更新插件文件（保留本机所有密钥与模型）...
git checkout -f -B main origin/main

echo.
echo [成功] 绑定并同步完成！以后每次只需双击「双击从GitHub拉取更新.bat」即可秒级同步！
pause
