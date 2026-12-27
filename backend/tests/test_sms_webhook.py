"""FastAPI endpoint tests for the satellite-SMS webhook."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.routers import sms as sms_router


def _make_mock_db(existing_incident=None):
    db = MagicMock()
    exec_res = MagicMock()
    exec_res.scalar_one_or_none.return_value = existing_incident
    db.execute = AsyncMock(return_value=exec_res)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


class TestSmsWebhookEndpoint:
    def test_ignores_non_protocol_sms_gracefully(self):
        app.dependency_overrides[get_db] = lambda: _make_mock_db()
        try:
            client = TestClient(app, raise_server_exceptions=True)
            resp = client.post(
                "/api/v1/sms/webhook",
                data={"Body": "Hello <script>", "From": "+919999999999"},
            )
            assert resp.status_code == 200
            assert "not recognised" in resp.text
            assert "<script>" not in resp.text
        finally:
            app.dependency_overrides.clear()

    def test_malformed_nner_payload_escapes_xml_in_twiml(self):
        app.dependency_overrides[get_db] = lambda: _make_mock_db()
        try:
            client = TestClient(app, raise_server_exceptions=True)
            resp = client.post(
                "/api/v1/sms/webhook",
                data={"Body": "NNER|INC1|<BAD>|C|0|0|d", "From": "+919999999999"},
            )
            assert resp.status_code == 200
            assert "&lt;BAD&gt;" in resp.text
        finally:
            app.dependency_overrides.clear()

    def test_duplicate_incident_id_is_acknowledged_without_insert(self):
        mock_db = _make_mock_db(existing_incident=SimpleNamespace(readable_id="INC102"))
        app.dependency_overrides[get_db] = lambda: mock_db
        try:
            client = TestClient(app, raise_server_exceptions=True)
            resp = client.post(
                "/api/v1/sms/webhook",
                data={
                    "Body": "NNER|INC102|LND|C|25.60|91.85|Road washed away",
                    "From": "+919999999999",
                },
            )
            assert resp.status_code == 200
            assert "already received" in resp.text
            mock_db.add.assert_not_called()
        finally:
            app.dependency_overrides.clear()

    def test_signature_validation_fails_closed_when_token_missing(self, monkeypatch):
        monkeypatch.setattr(sms_router.settings, "TWILIO_VALIDATE_SIGNATURE", True)
        monkeypatch.setattr(sms_router.settings, "TWILIO_AUTH_TOKEN", None)
        app.dependency_overrides[get_db] = lambda: _make_mock_db()
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/api/v1/sms/webhook",
                data={"Body": "NNER|INC102|LND|C|25.60|91.85|ok", "From": "+91000"},
            )
            assert resp.status_code == 500
        finally:
            app.dependency_overrides.clear()
