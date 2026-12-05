@echo off
chcp 65001 >nul
title 一键上传同步修改到 GitHub
cd /d "%~dp0"

git config core.quotepath false >nul 2>&1
git config user.name >nul 2>&1
if %errorlevel% neq 0 git config user.name "jiajimhg"
git config user.email >nul 2>&1
if %errorlevel% neq 0 git config user.email "jiajimhg@users.noreply.github.com"

echo ============================================================
echo   正在检查本地插件改动并同步上传至 GitHub...
echo   [白名单保护已开启：密钥、数据库、模型与输出图绝不会上传]
echo ============================================================
echo.

echo [0/3] 检测 ComfyTV 前端源码 (src / locales) 是否需要重新打包...
git status --porcelain -- "ComfyUI/custom_nodes/ComfyTV/src" "ComfyUI/custom_nodes/ComfyTV/locales" "ComfyUI/custom_nodes/ComfyTV/package.json" "ComfyUI/custom_nodes/ComfyTV/vite.config.mts" | findstr . >nul 2>&1
if %errorlevel% neq 0 goto :after_fe_build

echo [提示] 检测到前端源码有改动，正在自动执行 npm run build 更新 js/...
where npm.cmd >nul 2>&1
if %errorlevel% neq 0 goto :no_npm_err
pushd "ComfyUI\custom_nodes\ComfyTV"
if not exist "node_modules" call npm.cmd install
if %errorlevel% neq 0 goto :pop_build_err
call npm.cmd run build
if %errorlevel% neq 0 goto :pop_build_err
popd
echo [完成] 前端 js/ 已自动重新编译打包！
echo.

:after_fe_build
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

:no_npm_err
echo.
echo [错误] 检测到前端源码 src/ 有修改，但未找到 Node.js (npm.cmd)，无法自动编译 js/！
echo 请先安装 Node.js 或手动编译后再上传，防止远端网页界面不生效。
echo.
pause
exit /b 1

:pop_build_err
popd
:build_err
echo.
echo [错误] ComfyTV 前端编译失败，已中止上传！请修复上方报错后再重试。
echo.
pause
exit /b 1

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
