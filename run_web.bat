@echo off
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m app.web_server
) else (
    python -m app.web_server
)
pause
