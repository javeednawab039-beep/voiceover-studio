@echo off
setlocal
cd /d "%~dp0"
py -3.13 -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Dependency installation failed. Please use Python 3.11 or 3.12 instead.
    pause
    exit /b 1
)
py -3.13 -m streamlit run app.py
pause
