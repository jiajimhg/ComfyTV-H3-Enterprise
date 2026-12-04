@echo off
chcp 65001 >nul
title 一键从 GitHub 拉取最新更新
cd /d "%~dp0"

echo ============================================================
echo   正在从 GitHub 拉取最新 ComfyTV 与企业节点更新...
echo   （本机密钥 google_enterprise_config.json 与个人数据不受影响）
echo ============================================================
echo.

git pull --ff-only
if %errorlevel% neq 0 (
    echo.
    echo [提示] 检测到本机有未合并改动，正在安全暂存本机改动并同步最新远端版本...
    git stash push -m "auto-stash-before-pull"
    git pull --rebase
    git stash pop
)

echo.
echo [完成] 已同步至最新版本！请重启 ComfyUI 并在浏览器按 Ctrl+F5 强制刷新。
pause
