@echo off
rem VLC Modern launcher. You can drop a video onto this file or use "Open with".
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo First run: installing dependencies...
    python -m venv .venv
    if errorlevel 1 (
        echo Python 3.10+ from python.org is required.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        pause
        exit /b 1
    )
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py" %*
