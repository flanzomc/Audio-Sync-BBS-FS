@echo off
cd /d "%~dp0"
py -3.11 --version >nul 2>&1
if not errorlevel 1 (
    py -3.11 setup_backend.py
) else (
    py -3.12 --version >nul 2>&1
    if not errorlevel 1 (
        py -3.12 setup_backend.py
    ) else (
        py -3.10 --version >nul 2>&1
        if not errorlevel 1 (
            py -3.10 setup_backend.py
        ) else (
            python setup_backend.py
        )
    )
)
if errorlevel 1 echo Setup failed. Install 64-bit Python 3.11 with the Python launcher and try again. See the error above.
pause
