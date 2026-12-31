# FloodGuard AI — Backend API

FastAPI + MongoDB backend for **FloodGuard AI**, a hyperlocal urban waterlogging prediction and response prototype.

> **Prototype notice:** All seeded Mumbai locality values, fallback risk scores, and demo alerts are clearly labelled as simulated (`is_simulated: true`). Do **not** present demo risk scores as proven model accuracy or official public flood warnings.

## Project Structure

```text
backend/
├── app/
│   ├── main.py                  # FastAPI app, CORS, static /uploads, lifespan
│   ├── config.py                # Pydantic settings (.env loader)
│   ├── database.py              # Async MongoDB client (PyMongo AsyncMongoClient) & indexes
│   ├── schemas/                 # Request/response Pydantic models
│   ├── services/                # Risk classification, ML API client, duplicate checks, alerts, seeding
│   └── routers/                 # Health, Dashboard, Localities, Predictions, Reports, Alerts
├── tests/
│   └── test_api.py              # Automated API tests (in-memory MongoDB double)
├── seed_db.py                   # Optional standalone MongoDB seeder
├── requirements.txt
└── .env.example
```

## Quick Start

### 1. Create environment file

```powershell
Copy-Item backend\.env.example backend\.env
```

Configure `MONGODB_URI` in `backend\.env`:
- **Local MongoDB:** `mongodb://localhost:27017`
- **MongoDB Atlas (cloud):** `mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority`

### 2. Install dependencies

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 3. Run the FastAPI server

```powershell
cd backend
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

- Interactive Swagger docs: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/health`

On startup (when MongoDB is connected and `SEED_DEMO_DATA=true`), the server automatically creates indexes and idempotently seeds **8 Mumbai demo localities**, baseline alerts, sample citizen reports, and incident history.

## API Endpoints

### System & Dashboard
| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | API overview and endpoint map |
| `GET` | `/health` | MongoDB connectivity and ML API configuration status |
| `GET` | `/api/v1/dashboard` | Summary stats (risk counts, active alerts, recent reports, high-risk localities) |

### Localities
| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/localities` | List localities (`?city=`, `?risk_category=`, `?search=`) |
| `GET` | `/api/v1/localities/geojson` | GeoJSON `FeatureCollection` ready for Leaflet |
| `GET` | `/api/v1/localities/{slug}` | Get locality details |
| `POST` | `/api/v1/localities` | Create locality (auto-computes initial risk score) |
| `PATCH` | `/api/v1/localities/{slug}` | Update locality details or indicators |
| `DELETE` | `/api/v1/localities/{slug}` | Delete locality |
| `GET` | `/api/v1/localities/{slug}/history` | Verified incident history (Adaptive Locality Learning) |

### Flood Risk Prediction & What-If Simulation
| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/predictions` | Predict risk score/category from raw inputs |
| `POST` | `/api/v1/predictions/locality/{slug}` | Run prediction for stored locality, update status & optionally auto-alert |
| `POST` | `/api/v1/predictions/simulate` | **What-If simulation** (returns before/after comparison without modifying DB) |
| `GET` | `/api/v1/predictions/history` | List saved prediction records |

### Citizen Reports & Verification
| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/reports` | Submit report (JSON) with automatic duplicate & location/time checks |
| `POST` | `/api/v1/reports/upload` | Submit report with optional photo (`multipart/form-data`, served at `/uploads/...`) |
| `GET` | `/api/v1/reports` | List reports (`?status=`, `?locality_slug=`, `?potential_duplicate=`) |
| `GET` | `/api/v1/reports/{report_id}` | Get report details |
| `PATCH` | `/api/v1/reports/{report_id}/verify` | Admin `verify` or `reject`; verifying logs incident history & updates locality risk |
| `DELETE` | `/api/v1/reports/{report_id}` | Delete report |

### Alerts & Response
| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/alerts` | List alerts (`?is_active=`, `?severity=`, `?locality_slug=`) |
| `GET` | `/api/v1/alerts/{alert_id}` | Get alert details |
| `POST` | `/api/v1/alerts` | Create manual locality alert |
| `PATCH` | `/api/v1/alerts/{alert_id}/resolve` | Mark alert resolved with notes |
| `DELETE` | `/api/v1/alerts/{alert_id}` | Delete alert |

## Connecting the ML Team's Prediction API

When your ML teammate's Random Forest prediction endpoint is ready, update `backend\.env`:

```env
ML_API_ENABLED=true
ML_API_URL="http://localhost:8001/predict"
ML_API_TIMEOUT_SECONDS=5.0
```

**Request sent to ML API (`POST` JSON):**
```json
{
  "locality_slug": "kurla-west",
  "rainfall_mm": 88.0,
  "elevation_m": 3.5,
  "drainage_capacity": 24.0,
  "historical_flood_count": 14,
  "verified_incidents_count": 1,
  "soil_permeability": 0.18
}
```

**Accepted ML API response fields (flexible):**
- `risk_score`, `score`, `predicted_risk` (0–100), or `probability` (0–1 auto-scaled to 0–100)
- optional `risk_category` / `category` (`Low` | `Moderate` | `High` | `Critical`)
- optional `model_version`

If `ML_API_ENABLED=false` or the ML server is temporarily unreachable, the backend gracefully falls back to `simulated_fallback` and clearly marks the response (`model_source: "simulated_fallback"`, `is_simulated: true`).

## Running Tests

```powershell
backend\.venv\Scripts\pytest backend\tests -v
```

The test suite uses an in-memory MongoDB double so all endpoints, workflows, duplicate checks, What-If simulations, ML API integration (mocked), photo uploads, and adaptive incident logging can be verified even without a running MongoDB instance.
