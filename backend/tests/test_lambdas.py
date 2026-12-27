"""Unit tests for AWS Lambda handlers in infra/lambda/."""

import base64
import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_handler(rel_path: str, mod_name: str):
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTelemetryProcessorLambda:
    def test_parameterized_redshift_insert_and_stuck_vehicle_sns(self, monkeypatch):
        mod = _load_handler("infra/lambda/telemetry_processor/handler.py", "telemetry_handler")
        fake_redshift = MagicMock()
        fake_sns = MagicMock()
        monkeypatch.setattr(mod, "_get_redshift_client", lambda: fake_redshift)
        monkeypatch.setattr(mod, "_get_sns_client", lambda: fake_sns)
        monkeypatch.setattr(mod, "SNS_TOPIC_ARN", "arn:aws:sns:ap-south-1:123456:alerts")

        payload = base64.b64encode(json.dumps({
            "vehicle_id": "v-1'; DROP TABLE x; --",
            "lat": 26.14,
            "lng": 91.73,
            "speed": 0.0,
            "commodity_type": "MEDICINE",
            "origin_state": "Assam",
        }).encode()).decode()

        res = mod.lambda_handler({"Records": [{"kinesis": {"data": payload}}]}, None)
        assert res["processed"] == 1
        assert res["alerts_sent"] == 1

        call_kwargs = fake_redshift.execute_statement.call_args.kwargs
        assert ":vehicle_id" in call_kwargs["Sql"]
        assert "DROP TABLE" not in call_kwargs["Sql"]
        assert any(p["name"] == "vehicle_id" for p in call_kwargs["Parameters"])
        fake_sns.publish.assert_called_once()

    def test_skips_out_of_bounds_coordinates(self, monkeypatch):
        mod = _load_handler("infra/lambda/telemetry_processor/handler.py", "telemetry_handler_oob")
        fake_redshift = MagicMock()
        monkeypatch.setattr(mod, "_get_redshift_client", lambda: fake_redshift)
        monkeypatch.setattr(mod, "_get_sns_client", lambda: MagicMock())

        payload = base64.b64encode(json.dumps({
            "vehicle_id": "v-2",
            "lat": 999.0,
            "lng": 91.73,
        }).encode()).decode()

        res = mod.lambda_handler({"Records": [{"kinesis": {"data": payload}}]}, None)
        assert res["processed"] == 0
        fake_redshift.execute_statement.assert_not_called()


class TestFieldReportProcessorLambda:
    def test_processes_valid_and_rejects_invalid_reports(self):
        mod = _load_handler("infra/lambda/field_report_processor/handler.py", "field_handler")
        res = mod.lambda_handler({
            "device_id": "dev-1",
            "sync_timestamp": "2026-12-27T07:00:00Z",
            "reports": [
                {"report_id": "r1", "type": "landslide", "lat": 25.6, "lng": 91.8},
                {"report_id": "r2", "type": "flood", "lat": 999, "lng": 91.8},
                {"report_id": "r3", "lat": 25.6, "lng": 91.8},
            ],
        }, None)
        assert res["status"] == "PARTIAL_SUCCESS"
        assert res["processed"] == 1
        assert res["total"] == 3
        assert len(res["errors"]) == 2
