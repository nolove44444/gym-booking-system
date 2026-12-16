@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto install
py -3 -m venv .venv || python -m venv .venv || goto end
:install
.venv\Scripts\python.exe -c "import flask" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
:end
pause
