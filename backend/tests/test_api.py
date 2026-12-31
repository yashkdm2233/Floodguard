import copy
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.database import get_db
from app.main import create_app
from app.services.seed import seed_demo_data


@dataclass
class _InsertResult:
    inserted_id: ObjectId


@dataclass
class _DeleteResult:
    deleted_count: int


def _match_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, condition in query.items():
        value = doc.get(key)
        if isinstance(condition, dict):
            if "$in" in condition and value not in condition["$in"]:
                return False
            if "$ne" in condition and value == condition["$ne"]:
                return False
            if "$gte" in condition and (value is None or value < condition["$gte"]):
                return False
            if "$lte" in condition and (value is None or value > condition["$lte"]):
                return False
            if "$regex" in condition:
                flags = re.IGNORECASE if "i" in condition.get("$options", "") else 0
                if not isinstance(value, str) or re.search(condition["$regex"], value, flags) is None:
                    return False
        else:
            if value != condition:
                return False
    return True


class _FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, field: str, direction: int = 1) -> "_FakeCursor":
        reverse = direction < 0
        self._docs.sort(
            key=lambda d: (d.get(field) is not None, d.get(field) or 0),
            reverse=reverse,
        )
        return self

    async def to_list(self, length: int = 100) -> list[dict[str, Any]]:
        return [copy.deepcopy(d) for d in self._docs[:length]]


class _FakeCollection:
    def __init__(self, unique_field: str | None = None) -> None:
        self._docs: list[dict[str, Any]] = []
        self._unique_field = unique_field

    async def insert_one(self, doc: dict[str, Any]) -> _InsertResult:
        if self._unique_field is not None:
            for existing in self._docs:
                if existing.get(self._unique_field) == doc.get(self._unique_field):
                    raise DuplicateKeyError(f"Duplicate {self._unique_field}")
        stored = copy.deepcopy(doc)
        oid = stored.setdefault("_id", ObjectId())
        self._docs.append(stored)
        return _InsertResult(inserted_id=oid)

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self._docs:
            if _match_filter(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query: dict[str, Any]) -> _FakeCursor:
        matched = [copy.deepcopy(d) for d in self._docs if _match_filter(d, query)]
        return _FakeCursor(matched)

    async def count_documents(self, query: dict[str, Any]) -> int:
        return sum(1 for d in self._docs if _match_filter(d, query))

    async def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> None:
        for doc in self._docs:
            if _match_filter(doc, query):
                if "$set" in update:
                    for k, v in update["$set"].items():
                        doc[k] = copy.deepcopy(v)
                if "$inc" in update:
                    for k, v in update["$inc"].items():
                        doc[k] = doc.get(k, 0) + v
                return

    async def delete_one(self, query: dict[str, Any]) -> _DeleteResult:
        for idx, doc in enumerate(self._docs):
            if _match_filter(doc, query):
                self._docs.pop(idx)
                return _DeleteResult(deleted_count=1)
        return _DeleteResult(deleted_count=0)


class _FakeDatabase:
    def __init__(self) -> None:
        self._collections: dict[str, _FakeCollection] = {
            "localities": _FakeCollection(unique_field="slug"),
            "predictions": _FakeCollection(),
            "reports": _FakeCollection(),
            "alerts": _FakeCollection(),
            "incident_history": _FakeCollection(),
        }

    def __getitem__(self, name: str) -> _FakeCollection:
        return self._collections.setdefault(name, _FakeCollection())


@pytest.fixture()
def fake_db() -> _FakeDatabase:
    return _FakeDatabase()


@pytest.fixture()
def client(fake_db: _FakeDatabase, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SEED_DEMO_DATA", "false")
    monkeypatch.setenv("ML_API_ENABLED", "false")
    get_settings.cache_clear()

    import asyncio

    asyncio.run(seed_demo_data(fake_db))

    app = create_app()

    async def _override_get_db():
        return fake_db

    app.dependency_overrides[get_db] = _override_get_db

    with (
        patch("app.main.db_manager.connect", new=AsyncMock(return_value=False)),
        patch("app.main.db_manager.disconnect", new=AsyncMock(return_value=None)),
        TestClient(app) as tc,
    ):
        yield tc

    get_settings.cache_clear()


def test_root_and_health(client: TestClient) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "endpoints" in res.json()

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["database"]["engine"] == "MongoDB"
    assert "ml_prediction_api" in body


def test_seeded_localities_and_geojson(client: TestClient) -> None:
    res = client.get("/api/v1/localities")
    assert res.status_code == 200
    localities = res.json()
    assert len(localities) == 8
    assert all(loc["is_simulated"] is True for loc in localities)
    assert all(loc["risk_category"] in {"Low", "Moderate", "High", "Critical"} for loc in localities)

    # Search filter with regex special chars should not fail
    filtered = client.get("/api/v1/localities?search=Dadar)")
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1

    geo = client.get("/api/v1/localities/geojson")
    assert geo.status_code == 200
    fc = geo.json()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == 8


def test_locality_crud_and_conflict(client: TestClient) -> None:
    payload = {
        "name": "Chembur East",
        "slug": "chembur-east",
        "city": "Mumbai",
        "ward": "M-West Ward",
        "latitude": 19.0522,
        "longitude": 72.9005,
        "rainfall_mm": 60.0,
        "elevation_m": 6.0,
        "drainage_capacity": 45.0,
        "historical_flood_count": 5,
    }
    created = client.post("/api/v1/localities", json=payload)
    assert created.status_code == 201
    assert created.json()["risk_score"] is not None

    dup = client.post("/api/v1/localities", json=payload)
    assert dup.status_code == 409

    patched = client.patch(
        "/api/v1/localities/chembur-east",
        json={"rainfall_mm": 92.0, "latitude": 19.0530},
    )
    assert patched.status_code == 200
    assert patched.json()["rainfall_mm"] == 92.0
    assert patched.json()["location"]["coordinates"] == [72.9005, 19.0530]

    deleted = client.delete("/api/v1/localities/chembur-east")
    assert deleted.status_code == 200
    assert client.get("/api/v1/localities/chembur-east").status_code == 404


def test_prediction_fallback_and_what_if_simulation(client: TestClient) -> None:
    pred = client.post(
        "/api/v1/predictions",
        json={
            "locality_slug": "kurla-west",
            "rainfall_mm": 95.0,
            "elevation_m": 3.0,
            "drainage_capacity": 20.0,
            "historical_flood_count": 12,
        },
    )
    assert pred.status_code == 200
    body = pred.json()
    assert body["model_source"] == "simulated_fallback"
    assert body["is_simulated"] is True
    assert body["risk_category"] in {"High", "Critical"}

    before_loc = client.get("/api/v1/localities/powai").json()
    sim = client.post(
        "/api/v1/predictions/simulate",
        json={
            "locality_slug": "powai",
            "rainfall_mm": 100.0,
            "drainage_capacity": 10.0,
        },
    )
    assert sim.status_code == 200
    sim_body = sim.json()
    assert sim_body["is_simulation"] is True
    assert sim_body["delta_score"] > 0
    assert sim_body["after"]["risk_score"] > sim_body["before"]["risk_score"]

    # Simulation must NOT mutate the stored locality
    after_loc = client.get("/api/v1/localities/powai").json()
    assert after_loc["rainfall_mm"] == before_loc["rainfall_mm"]
    assert after_loc["risk_score"] == before_loc["risk_score"]


def test_external_ml_api_connection(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ML_API_ENABLED", "true")
    monkeypatch.setenv("ML_API_URL", "http://ml-service.test/predict")
    get_settings.cache_clear()

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {"probability": 0.87, "model_version": "rf-v0.1"}

    mock_post = AsyncMock(return_value=_FakeResponse())
    with patch("app.services.prediction_client.httpx.AsyncClient.post", new=mock_post):
        res = client.post("/api/v1/predictions/locality/sion?auto_alert=true")

    assert res.status_code == 200
    data = res.json()
    assert data["model_source"] == "ml_api"
    assert data["risk_score"] == 87.0
    assert data["risk_category"] == "Critical"
    assert data["model_version"] == "rf-v0.1"
    assert data["auto_alert_id"] is not None
    get_settings.cache_clear()


def test_citizen_report_duplicate_check_and_verification_learning(
    client: TestClient,
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    r1 = client.post(
        "/api/v1/reports",
        json={
            "locality_slug": "sion",
            "latitude": 19.0434,
            "longitude": 72.8633,
            "description": "Heavy waterlogging blocking Sion Circle lane.",
            "water_depth_cm": 32.0,
            "reported_at": now_iso,
        },
    )
    assert r1.status_code == 201
    report1 = r1.json()
    assert report1["status"] == "pending"
    assert report1["is_potential_duplicate"] is False

    # Near-duplicate submission within radius & time window
    r2 = client.post(
        "/api/v1/reports",
        json={
            "locality_slug": "sion",
            "latitude": 19.0436,
            "longitude": 72.8635,
            "description": "Water logged again right near Sion Circle.",
            "reported_at": now_iso,
        },
    )
    assert r2.status_code == 201
    report2 = r2.json()
    assert report2["is_potential_duplicate"] is True
    assert len(report2["possible_duplicates"]) == 1

    # Admin verifies report 1 -> Adaptive Locality Learning updates locality & history
    loc_before = client.get("/api/v1/localities/sion").json()
    hist_before = client.get("/api/v1/localities/sion/history").json()

    verified = client.patch(
        f"/api/v1/reports/{report1['id']}/verify",
        json={"action": "verify", "reviewed_by": "admin-1", "admin_notes": "Confirmed via CCTV."},
    )
    assert verified.status_code == 200
    assert verified.json()["status"] == "verified"
    assert verified.json()["incident_history_id"] is not None

    loc_after = client.get("/api/v1/localities/sion").json()
    hist_after = client.get("/api/v1/localities/sion/history").json()
    assert loc_after["verified_incidents_count"] == loc_before["verified_incidents_count"] + 1
    assert len(hist_after) == len(hist_before) + 1

    # Admin rejects duplicate report 2
    rejected = client.patch(
        f"/api/v1/reports/{report2['id']}/verify",
        json={"action": "reject", "admin_notes": "Duplicate of verified report."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"


def test_citizen_report_photo_upload(client: TestClient) -> None:
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    res = client.post(
        "/api/v1/reports/upload",
        data={
            "locality_slug": "bandra-west",
            "latitude": "19.0596",
            "longitude": "72.8295",
            "description": "Minor pooling near Hill Road junction.",
            "water_depth_cm": "15",
        },
        files={"photo": ("street.png", png_bytes, "image/png")},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["photo_url"] is not None
    assert body["photo_url"].startswith("/uploads/")
    assert body["photo_url"].endswith(".png")

    # Clean up uploaded test file
    from app.config import get_settings as _gs

    filename = body["photo_url"].split("/")[-1]
    (_gs().upload_path / filename).unlink(missing_ok=True)


def test_alerts_and_dashboard_summary(client: TestClient) -> None:
    created = client.post(
        "/api/v1/alerts",
        json={
            "locality_slug": "bandra-west",
            "severity": "High",
            "title": "Demo Heavy Rain Advisory — Bandra West",
            "message": "Simulated advisory for prototype demonstration.",
        },
    )
    assert created.status_code == 201
    alert = created.json()
    assert alert["is_active"] is True
    assert len(alert["recommended_actions"]) > 0

    resolved = client.patch(
        f"/api/v1/alerts/{alert['id']}/resolve",
        json={"resolved_by": "ops-lead", "resolution_notes": "Water receded."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["is_active"] is False

    bad_id = client.get("/api/v1/alerts/not-an-object-id")
    assert bad_id.status_code == 400

    dashboard = client.get("/api/v1/dashboard")
    assert dashboard.status_code == 200
    summary = dashboard.json()
    assert summary["total_localities"] == 8
    assert summary["simulated_localities_count"] == 8
    assert sum(summary["risk_counts"].values()) == 8
    assert summary["active_alerts_count"] >= 1
    assert summary["total_reports_count"] == 2
