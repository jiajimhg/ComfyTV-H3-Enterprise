@echo off
chcp 65001 >nul
title 一键上传同步修改到 GitHub
cd /d "%~dp0"

echo ============================================================
echo   正在检查本地插件改动并同步上传至 GitHub...
echo   （白名单保护已开启：密钥、数据库、模型与输出图绝不会上传）
echo ============================================================
echo.

git status --short
echo.

git add .
git diff --cached --quiet
if %errorlevel% equ 0 (
    echo [提示] 当前没有检测到新的代码改动，无需上传。
    pause
    exit /b 0
)

for /f "tokens=1-3 delims=/ " %%a in ('date /t') do set mydate=%%a-%%b-%%c
set msg=Sync update (%date% %time:~0,8%)
git commit -m "%msg%"
if %errorlevel% neq 0 (
    echo [错误] Git 提交失败，请检查上方提示信息。
    pause
    exit /b 1
)

git push
if %errorlevel% neq 0 (
    echo [错误] 推送至 GitHub 失败，请检查网络或代理连接后重试。
    pause
    exit /b 1
)

echo.
echo [成功] 已成功同步上传到 GitHub！另一台电脑双击「双击从GitHub拉取更新.bat」即可同步。
pause
