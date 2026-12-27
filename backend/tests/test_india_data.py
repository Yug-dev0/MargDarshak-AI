"""Integrity checks for the Pan-India spatial grid and highway topology."""

import networkx as nx

from app.india_data import (
    INDIA_GRID_CELLS,
    INDIA_ROAD_EDGES,
    INDIA_ROAD_NODES,
    INITIAL_RISK_DATA,
)


class TestIndiaGridCells:
    def test_coordinates_fall_within_india_bounding_box(self):
        for cell in INDIA_GRID_CELLS:
            assert 6.0 <= cell["lat"] <= 38.0, f"Out-of-bounds lat for {cell['district']}"
            assert 68.0 <= cell["lng"] <= 98.0, f"Out-of-bounds lng for {cell['district']}"
            assert 0.0 <= cell["susceptibility"] <= 1.0
            assert cell["slope"] >= 0.0

    def test_every_grid_district_has_initial_risk_baseline(self):
        missing = [
            c["district"] for c in INDIA_GRID_CELLS if c["district"] not in INITIAL_RISK_DATA
        ]
        assert not missing, f"Districts missing INITIAL_RISK_DATA: {missing}"


class TestIndiaRoadNetwork:
    def test_every_edge_references_valid_nodes_and_positive_metrics(self):
        for src, tgt, name, rclass, length_km, speed, hazard, coords in INDIA_ROAD_EDGES:
            assert src in INDIA_ROAD_NODES, f"Missing source node {src} on {name}"
            assert tgt in INDIA_ROAD_NODES, f"Missing target node {tgt} on {name}"
            assert src != tgt, f"Self-loop on node {src}"
            assert length_km > 0
            assert speed > 0
            assert 0.0 <= hazard <= 1.0
            assert len(coords) >= 2
            assert rclass in {"NH", "SH", "MDR", "RURAL"}

    def test_national_highway_graph_is_single_connected_component(self):
        g = nx.Graph()
        for nid in INDIA_ROAD_NODES:
            g.add_node(nid)
        for src, tgt, *_ in INDIA_ROAD_EDGES:
            g.add_edge(src, tgt)
        assert nx.is_connected(g), "Pan-India road network has disconnected hubs!"
