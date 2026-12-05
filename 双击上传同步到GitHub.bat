@echo off
chcp 65001 >nul
title 一键上传同步修改到 GitHub
cd /d "%~dp0"

echo ============================================================
echo   正在检查本地插件改动并同步上传至 GitHub...
echo   [白名单保护已开启：密钥、数据库、模型与输出图绝不会上传]
echo ============================================================
echo.

echo [1/3] 扫描待同步的改动文件：
git status --short
echo.

git add .
git diff --cached --quiet
if %errorlevel% equ 0 goto :no_changes

echo [2/3] 正在打包本地提交快照...
git commit -m "Sync ComfyTV-H3-Enterprise update"
if %errorlevel% neq 0 goto :commit_err

echo.
echo [3/3] 正在推送到 GitHub (实时显示进度)...
git push --progress
if %errorlevel% equ 0 goto :push_ok

echo.
echo [提示] 直连推送超时，正在尝试通过本地代理端口 (10808 / 7890) 重试...
git -c http.https://github.com.proxy="socks5h://127.0.0.1:10808" push --progress
if %errorlevel% equ 0 goto :push_ok
git -c http.https://github.com.proxy="socks5h://127.0.0.1:7890" push --progress
if %errorlevel% equ 0 goto :push_ok
goto :push_err

:no_changes
echo [提示] 当前已是最新状态，没有检测到新的代码改动，无需上传。
echo.
pause
exit /b 0

:commit_err
echo.
echo [错误] Git 本地提交失败，请查看上方报错信息。
echo.
pause
exit /b 1

:push_err
echo.
echo [错误] 推送至 GitHub 失败，请确认代理已开启后重新双击运行。
echo.
pause
exit /b 1

:push_ok
echo.
echo ============================================================
echo   [成功] 已成功同步上传到 GitHub！
echo   - 另一台电脑：双击「双击从GitHub拉取更新.bat」即可同步
echo   - Colab 云端：勾选 UPDATE_COMFYTV 运行即可拉取最新版
echo ============================================================
echo.
pause
exit /b 0
