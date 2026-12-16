@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo 未找到 Python，请先安装 Python 3.9 或更高版本并勾选 "Add to PATH"。
    echo.
    pause
    exit /b 1
)

python main.py
if errorlevel 1 (
    echo.
    echo 程序异常退出，请查看上方错误信息。
    pause
)
