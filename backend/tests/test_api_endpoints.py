"""FastAPI endpoint tests for health, incident uploads, hubs, and trip creation."""

from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app


def _empty_db():
    db = MagicMock()
    exec_res = MagicMock()
    exec_res.scalar_one_or_none.return_value = None
    exec_res.scalars.return_value.all.return_value = []
    exec_res.all.return_value = []
    db.execute = AsyncMock(return_value=exec_res)
    db.get = AsyncMock(return_value=None)
    return db


class TestCoreApiEndpoints:
    def test_health_endpoint_returns_ok(self):
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["service"] == "margdarshak-ai-backend"

    def test_hubs_endpoint_returns_pan_india_nodes(self):
        client = TestClient(app)
        resp = client.get("/api/v1/routing/hubs")
        assert resp.status_code == 200
        hubs = resp.json()["hubs"]
        assert len(hubs) >= 60
        assert any(h["name"] == "Guwahati Hub" for h in hubs)

    def test_incident_rejects_unsupported_image_extension(self):
        app.dependency_overrides[get_db] = lambda: _empty_db()
        try:
            client = TestClient(app)
            resp = client.post(
                "/api/v1/incident",
                data={"type": "landslide", "lat": "26.14", "lng": "91.73"},
                files={"image": ("payload.exe", b"MZ...", "application/octet-stream")},
            )
            assert resp.status_code == 415
        finally:
            app.dependency_overrides.clear()

    def test_create_trip_rejects_unknown_hub_without_coordinates(self):
        app.dependency_overrides[get_db] = lambda: _empty_db()
        try:
            client = TestClient(app)
            resp = client.post(
                "/api/v1/routing/trips",
                json={
                    "origin_name": "Atlantis",
                    "dest_name": "Mumbai JNPT Hub",
                    "license_plate": "MH-01-AB-1234",
                },
            )
            assert resp.status_code == 422
        finally:
            app.dependency_overrides.clear()

    def test_update_trip_status_returns_404_when_missing(self):
        app.dependency_overrides[get_db] = lambda: _empty_db()
        try:
            client = TestClient(app)
            resp = client.patch(
                "/api/v1/routing/trips/00000000-0000-0000-0000-000000000001/status",
                json={"status": "PENDING"},
            )
            assert resp.status_code == 404
        finally:
            app.dependency_overrides.clear()
