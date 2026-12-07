@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 一键安装或修复 TTS 配音套件 (IndexTTS-2.5 + Qwen3-TTS)
"%~dp0python_embeded\python.exe" -u "%~dp0setup_tts_suite.py"
echo.
pause
