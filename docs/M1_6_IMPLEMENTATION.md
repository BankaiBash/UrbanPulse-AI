# M1.6 Implementation Guide — UrbanPulse AI Frontend Dashboard

## Setup & Local Startup (Windows PowerShell)

**Terminal 1 — FastAPI Backend** (`http://127.0.0.1:8000`)
```powershell
$env:PYTHONPATH = "src;backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React Frontend** (`http://localhost:5173`)
```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

## Testing & Production Build
```powershell
cd frontend
npm test
npm run build
```

## Remaining Limitations
- OpenAQ air-quality measurements remain unavailable until `OPENAQ_API_KEY` is configured in `.env`.
- OSM road & waterway layers remain unavailable (`NULL`) until Overpass or Geofabrik offline extraction is run.
- Copernicus DEM GLO-30 is a DSM (includes building/tree heights), not a bare-earth DTM.
