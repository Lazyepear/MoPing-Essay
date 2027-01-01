@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 优先使用项目自带的 .venv，避免系统 PATH 里的 python 没装依赖时启动失败
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (
    where python >nul 2>nul
    if errorlevel 1 (
        echo.
        echo 未找到 Python，请先安装 Python 3.9 或更高版本并勾选 "Add to PATH"。
        echo.
        pause
        exit /b 1
    )
    set "PY=python"
)

"%PY%" main.py
if errorlevel 1 (
    echo.
    echo 程序异常退出，请查看上方错误信息。
    pause
)
