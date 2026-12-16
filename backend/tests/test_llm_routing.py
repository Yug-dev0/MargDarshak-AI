"""Unit tests for Groq LLM route alternatives normalization and fallback."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import llm_routing


class TestJsonAndNormalization:
    def test_extracts_fenced_json_array(self):
        fenced = '```json\n[{"id":"a","quality":"OPTIMAL","label":"NH-27","extraTime":10,"distance":120,"hazardScore":0.1,"description":"Clear"}]\n```'
        parsed = llm_routing._extract_json_payload(fenced)
        assert isinstance(parsed, list)
        assert parsed[0]["id"] == "a"

    def test_normalizes_dict_wrapper_and_clamps_values(self):
        raw = {
            "routes": [
                {
                    "id": "r1",
                    "quality": "BOGUS",
                    "label": "Bypass",
                    "extraTime": "25",
                    "distance": -10,
                    "hazardScore": 4.2,
                    "description": "Detour",
                }
            ]
        }
        norm = llm_routing._normalize_alternatives(raw)
        assert len(norm) == 1
        assert norm[0]["quality"] == "OPTIMAL"
        assert norm[0]["extraTime"] == 25
        assert norm[0]["distance"] == 0
        assert norm[0]["hazardScore"] == 1.0


class TestGenerateAlternativeRoutes:
    @pytest.mark.asyncio
    async def test_returns_three_deterministic_routes_without_api_key(self, monkeypatch):
        monkeypatch.setattr(llm_routing, "client", None)
        routes = await llm_routing.generate_alternative_routes(
            "Guwahati", "Shillong", "MEDICINE", "landslide"
        )
        assert len(routes) == 3
        assert [r["quality"] for r in routes] == ["OPTIMAL", "ALTERNATE", "LAST_RESORT"]

    @pytest.mark.asyncio
    async def test_parses_groq_completion_and_falls_back_on_error(self, monkeypatch):
        fake_resp = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='```json\n[{"id":"r1","quality":"OPTIMAL","label":"Via Coimbatore","extraTime":12,"distance":210,"hazardScore":0.15,"description":"Safe"}]\n```'
                    )
                )
            ]
        )
        fake_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=AsyncMock(return_value=fake_resp))
            )
        )
        monkeypatch.setattr(llm_routing, "client", fake_client)

        routes = await llm_routing.generate_alternative_routes(
            "Bengaluru", "Kochi", "GENERAL", "landslide"
        )
        assert len(routes) == 1
        assert routes[0]["label"] == "Via Coimbatore"

        # Now simulate Groq failure → graceful fallback
        fake_client.chat.completions.create = AsyncMock(side_effect=RuntimeError("rate limit"))
        fallback = await llm_routing.generate_alternative_routes(
            "Bengaluru", "Kochi", "GENERAL", "landslide"
        )
        assert len(fallback) == 3
        assert fallback[0]["quality"] == "OPTIMAL"
