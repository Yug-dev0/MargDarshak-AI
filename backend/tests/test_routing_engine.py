"""Unit tests for the DynamicGraphRouter A* pathfinding and cost engine."""

import pytest

from app.routing_engine import ALPHA_HAZARD, BETA_GRADIENT, DynamicGraphRouter


def _sample_edges():
    return [
        {
            "edge_id": 1,
            "source_node": 1,
            "target_node": 2,
            "road_name": "NH6",
            "road_class": "NH",
            "length_km": 50.0,
            "base_speed_kmh": 50.0,
            "base_duration_min": 60.0,
            "is_active": True,
            "current_status": "CLEAR",
            "current_hazard_penalty": 0.0,
            "coordinates": [[91.73, 26.14], [91.89, 25.58]],
        },
        {
            "edge_id": 2,
            "source_node": 1,
            "target_node": 3,
            "road_name": "NH6-Bypass",
            "road_class": "SH",
            "length_km": 55.0,
            "base_speed_kmh": 50.0,
            "base_duration_min": 66.0,
            "is_active": True,
            "current_status": "CLEAR",
            "current_hazard_penalty": 0.0,
            "coordinates": [[91.73, 26.14], [91.88, 25.89]],
        },
        {
            "edge_id": 3,
            "source_node": 3,
            "target_node": 2,
            "road_name": "SH-5",
            "road_class": "SH",
            "length_km": 45.0,
            "base_speed_kmh": 45.0,
            "base_duration_min": 60.0,
            "is_active": True,
            "current_status": "CLEAR",
            "current_hazard_penalty": 0.0,
            "coordinates": [[91.88, 25.89], [91.89, 25.58]],
        },
    ]


def _sample_nodes():
    return {
        1: {"name": "Guwahati Hub", "lng": 91.7362, "lat": 26.1445},
        2: {"name": "Shillong", "lng": 91.8933, "lat": 25.5788},
        3: {"name": "Nongpoh", "lng": 91.8770, "lat": 25.8920},
    }


class TestDynamicGraphRouter:
    def test_selects_shortest_clear_route(self):
        router = DynamicGraphRouter()
        router.build_graph(_sample_edges(), _sample_nodes())
        res = router.compute_optimal_route(1, 2)
        assert res is not None
        assert res["path_nodes"] == [1, 2]
        assert res["total_distance_km"] == 50.0
        assert res["estimated_duration_min"] == 60.0
        assert res["bypassed_blocked_count"] == 0

    def test_detours_around_blocked_edge(self):
        router = DynamicGraphRouter()
        router.build_graph(_sample_edges(), _sample_nodes())
        costs = router.apply_dynamic_costs(blocked_edge_ids=[1])
        assert costs["blocked_count"] == 1

        res = router.compute_optimal_route(1, 2)
        assert res is not None
        assert res["path_nodes"] == [1, 3, 2]
        assert res["total_distance_km"] == 100.0
        assert res["estimated_duration_min"] == 126.0
        assert res["baseline_duration_min"] == 60.0
        assert res["bypassed_blocked_count"] == 1

    def test_returns_none_when_all_paths_blocked(self):
        router = DynamicGraphRouter()
        router.build_graph(_sample_edges(), _sample_nodes())
        router.apply_dynamic_costs(blocked_edge_ids=[1, 2])
        assert router.compute_optimal_route(1, 2) is None

    def test_excludes_inactive_edges(self):
        edges = _sample_edges()
        edges[0]["is_active"] = False
        router = DynamicGraphRouter()
        router.build_graph(edges, _sample_nodes())
        res = router.compute_optimal_route(1, 2)
        assert res["path_nodes"] == [1, 3, 2]

    def test_prd_cost_formula_applies_alpha_and_beta(self):
        router = DynamicGraphRouter()
        router.build_graph(_sample_edges(), _sample_nodes())
        costs = router.apply_dynamic_costs(
            hazard_penalties={1: 0.8},
            gradient_factors={1: 0.5},
        )
        assert costs["penalised_count"] == 1
        expected_weight = 60.0 * (1.0 + ALPHA_HAZARD * 0.8 + BETA_GRADIENT * 0.5)
        assert router.graph[1][2]["weight"] == pytest.approx(expected_weight)
        # Penalised direct edge (60 * 3.9 = 234m) is slower than bypass (126m)
        res = router.compute_optimal_route(1, 2)
        assert res["path_nodes"] == [1, 3, 2]

    def test_haversine_nearest_node_finds_closest_hub(self):
        router = DynamicGraphRouter()
        router.build_graph(_sample_edges(), _sample_nodes())
        assert router.find_nearest_node(91.74, 26.14) == 1
        assert router.find_nearest_node(91.88, 25.89) == 3
        assert router.find_nearest_node(91.89, 25.58) == 2

    def test_turn_by_turn_instructions_cover_departure_and_arrival(self):
        router = DynamicGraphRouter()
        router.build_graph(_sample_edges(), _sample_nodes())
        steps = router.generate_turn_by_turn([1, 3, 2])
        assert len(steps) == 3
        assert "Depart Guwahati Hub" in steps[0]["instruction"]
        assert "Nongpoh" in steps[1]["instruction"]
        assert "Arrive at Shillong" in steps[2]["instruction"]
