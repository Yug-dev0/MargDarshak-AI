"""Tests for RiskAssessmentEngine batch evaluation and factor explanations."""

from app.risk_engine import RiskAssessmentEngine, risk_engine


class TestRiskEngineBatchAndFactors:
    def test_evaluate_batch_preserves_order_and_schema(self):
        cells = [
            {
                "weather_data": {
                    "rainfall_1h_mm": 0.0,
                    "rainfall_24h_mm": 2.0,
                    "soil_saturation_pct": 15.0,
                },
                "terrain_data": {
                    "avg_slope_degrees": 2.0,
                    "elevation_meters": 50.0,
                    "landslide_susceptibility_base": 0.05,
                },
            },
            {
                "weather_data": {
                    "rainfall_1h_mm": 65.0,
                    "rainfall_24h_mm": 280.0,
                    "soil_saturation_pct": 95.0,
                },
                "terrain_data": {
                    "avg_slope_degrees": 45.0,
                    "elevation_meters": 1850.0,
                    "landslide_susceptibility_base": 0.90,
                },
            },
        ]

        results = risk_engine.evaluate_batch(cells)
        assert len(results) == 2
        assert results[0]["composite_risk_level"] == "LOW"
        assert results[1]["composite_risk_level"] in ("HIGH", "CRITICAL")
        for r in results:
            assert 0.0 <= r["landslide_risk_score"] <= 1.0
            assert 0.0 <= r["flood_risk_score"] <= 1.0
            assert r["primary_contributing_factor"]

    def test_primary_factor_distinguishes_flash_flood_vs_steep_slope(self):
        engine = RiskAssessmentEngine()
        steep = engine._determine_primary_factor(
            {"rainfall_24h_mm": 200, "rainfall_1h_mm": 20, "soil_saturation_pct": 85},
            {"avg_slope_degrees": 38},
            landslide_score=0.82,
            flood_score=0.30,
        )
        assert "steep slope" in steep.lower()

        flash = engine._determine_primary_factor(
            {"rainfall_24h_mm": 120, "rainfall_1h_mm": 55, "soil_saturation_pct": 70},
            {"avg_slope_degrees": 2},
            landslide_score=0.15,
            flood_score=0.78,
        )
        assert "flash flood" in flash.lower()
