@echo off
rem buddypick: start auth server (8021), API (8020) and UI (8501)
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [setup] creating .venv ...
  py -3.11 -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
if not exist eval\report.json .venv\Scripts\python -m eval.run_eval
start "buddypick AUTH" cmd /k ".venv\Scripts\python -m uvicorn app.security.aserver:app --port 8021"
start "buddypick API" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --port 8020"
timeout /t 4 >nul
start "buddypick UI" cmd /k ".venv\Scripts\python -m streamlit run ui\app.py --server.port 8501"
timeout /t 4 >nul
start http://localhost:8501
