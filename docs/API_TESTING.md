# UrbanPulse AI — API Testing Guide

## Automated Verification (Windows PowerShell)
```powershell
.\.venv\Scripts\ruff.exe check src backend tests
.\.venv\Scripts\mypy.exe src backend
.\.venv\Scripts\python.exe -m pytest
```

## Live Local Probe (Windows PowerShell)
```powershell
# Terminal 1 — Start backend
$env:PYTHONPATH = "src;backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Probe key endpoints
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/warehouse/summary
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/warehouse/spatial/aggregates?resolution=7&limit=3"
```
