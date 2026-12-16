"""Unit tests for the deterministic route telemetry simulator."""

import json

import httpx
import pytest

from app.services import route_simulator
from app.services.route_simulator import (
    CORRIDOR_WAYPOINTS,
    RouteSimulator,
    _haversine_m,
    load_corridor_polyline,
)


class TestHaversineAndInterpolation:
    def test_haversine_zero_for_identical_points(self):
        assert _haversine_m((91.7362, 26.1445), (91.7362, 26.1445)) == 0.0

    def test_haversine_guwahati_shillong_distance_is_plausible(self):
        dist_km = _haversine_m(CORRIDOR_WAYPOINTS[0], CORRIDOR_WAYPOINTS[-1]) / 1000.0
        assert 55.0 < dist_km < 85.0

    def test_interpolate_wraps_smoothly_around_loop(self):
        sim = RouteSimulator()
        sim._polyline = [(0.0, 0.0), (0.0, 1.0)]
        seg_m = _haversine_m((0.0, 0.0), (0.0, 1.0))
        sim._cumulative_m = [0.0, seg_m]
        sim._total_m = seg_m

        mid_lng, mid_lat = sim._interpolate(seg_m / 2.0)
        assert mid_lng == pytest.approx(0.0)
        assert mid_lat == pytest.approx(0.5, abs=1e-6)

        # Past total_m wraps back into [0, total_m)
        wrap_lng, wrap_lat = sim._interpolate(seg_m * 1.5)
        assert wrap_lng == pytest.approx(mid_lng)
        assert wrap_lat == pytest.approx(mid_lat)


class TestCorridorPolylineLoading:
    @pytest.mark.asyncio
    async def test_loads_from_cache_without_network(self, tmp_path, monkeypatch):
        cache_file = tmp_path / "corridor.json"
        expected = [[91.7, 26.1], [91.8, 25.9], [91.9, 25.6]]
        cache_file.write_text(json.dumps(expected))
        monkeypatch.setattr(route_simulator.settings, "SIM_ROUTE_CACHE", str(cache_file))

        async def _should_not_call(*_args, **_kwargs):
            raise AssertionError("OSRM should not be queried when cache exists")

        monkeypatch.setattr(httpx.AsyncClient, "get", _should_not_call)

        coords = await load_corridor_polyline()
        assert coords == [(91.7, 26.1), (91.8, 25.9), (91.9, 25.6)]

    @pytest.mark.asyncio
    async def test_falls_back_to_corridor_waypoints_when_osrm_fails(self, tmp_path, monkeypatch):
        cache_file = tmp_path / "missing_corridor.json"
        monkeypatch.setattr(route_simulator.settings, "SIM_ROUTE_CACHE", str(cache_file))

        async def _fail(*_args, **_kwargs):
            raise httpx.ConnectError("offline")

        monkeypatch.setattr(httpx.AsyncClient, "get", _fail)

        coords = await load_corridor_polyline()
        assert coords == list(CORRIDOR_WAYPOINTS)
