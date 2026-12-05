@echo off
chcp 65001 >nul
title 一键从 GitHub 拉取最新更新
cd /d "%~dp0"

echo ============================================================
echo   正在从 GitHub 拉取最新 ComfyTV 与企业节点更新...
echo   [本机密钥 google_enterprise_config.json 与个人数据不受影响]
echo ============================================================
echo.

echo [1/2] 正在连接 GitHub 拉取更新 (实时进度)...
git pull --ff-only --progress
if %errorlevel% equ 0 goto :pull_ok

echo.
echo [提示] 正在安全暂存本机改动并合并最新远端版本...
git stash push -m "auto-stash-before-pull"
git pull --rebase --progress
if %errorlevel% neq 0 goto :pull_retry_proxy
git stash pop >nul 2>&1
goto :pull_ok

:pull_retry_proxy
echo [提示] 尝试通过本地代理端口 (10808 / 7890) 拉取...
git -c http.https://github.com.proxy="socks5h://127.0.0.1:10808" pull --rebase --progress
if %errorlevel% equ 0 goto :pop_and_ok
git -c http.https://github.com.proxy="socks5h://127.0.0.1:7890" pull --rebase --progress
if %errorlevel% equ 0 goto :pop_and_ok
git stash pop >nul 2>&1
echo.
echo [错误] 拉取失败，请确认网络或代理开启后重试。
echo.
pause
exit /b 1

:pop_and_ok
git stash pop >nul 2>&1

:pull_ok
echo.
echo ============================================================
echo   [2/2 完成] 已同步至最新版本！
echo   请重启 ComfyUI 并在浏览器按 Ctrl+F5 强制刷新画布。
echo ============================================================
echo.
pause
exit /b 0
