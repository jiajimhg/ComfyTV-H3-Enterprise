@echo off
chcp 65001 >nul
title 首次绑定 GitHub 同步仓库
cd /d "%~dp0"

echo ============================================================
echo   正在将当前 ComfyUI_H3 目录绑定至你的公开 GitHub 仓库：
echo   https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git
echo   [本机密钥 google_enterprise_config.json、模型与个人数据完全保留]
echo ============================================================
echo.

if not exist ".git" git init -b main
git remote remove origin >nul 2>&1
git remote add origin https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git

echo [1/2] 正在从 GitHub 下载最新插件与前端包 (实时进度)...
git fetch origin main --progress
if %errorlevel% equ 0 goto :do_checkout

echo [提示] 直连超时，尝试通过 v2rayN 端口 10808 拉取...
git config http.https://github.com.proxy "socks5h://127.0.0.1:10808"
git fetch origin main --progress
if %errorlevel% equ 0 goto :do_checkout

echo [提示] 尝试通过 Clash 默认端口 7890 拉取...
git config http.https://github.com.proxy "socks5h://127.0.0.1:7890"
git fetch origin main --progress
if %errorlevel% equ 0 goto :do_checkout

git config --unset http.https://github.com.proxy >nul 2>&1
echo.
echo [错误] 连接 GitHub 失败，请确认代理已开启后重试。
echo.
pause
exit /b 1

:do_checkout
echo.
echo [2/2] 正在覆盖更新插件文件...
git checkout -f -B main origin/main

echo.
echo [成功] 绑定并同步完成！以后每次只需双击「双击从GitHub拉取更新.bat」即可！
echo.
pause
exit /b 0
