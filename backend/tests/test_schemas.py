"""Validation tests for Pydantic request/response schemas."""

import uuid

import pytest
from pydantic import ValidationError

from app.models import CommodityType, TripPriority, VehicleClass
from app.schemas import (
    GovtFleetRegisterRequest,
    RouteCalculateRequest,
    TelemetryCreate,
    TripCreateRequest,
)


class TestSchemaValidation:
    def test_telemetry_rejects_out_of_bounds_coordinates_and_negative_speed(self):
        vid = uuid.uuid4()
        valid = TelemetryCreate(vehicle_id=vid, lat=26.14, lng=91.73, speed=42.5)
        assert valid.lat == 26.14

        with pytest.raises(ValidationError):
            TelemetryCreate(vehicle_id=vid, lat=95.0, lng=91.73, speed=10.0)
        with pytest.raises(ValidationError):
            TelemetryCreate(vehicle_id=vid, lat=26.14, lng=190.0, speed=10.0)
        with pytest.raises(ValidationError):
            TelemetryCreate(vehicle_id=vid, lat=26.14, lng=91.73, speed=-5.0)

    def test_govt_fleet_register_validates_capacity_and_plate(self):
        req = GovtFleetRegisterRequest(
            license_plate="UK-07-EM-1082",
            vehicle_class=VehicleClass.AMBULANCE,
            cargo_capacity_tons=3.5,
            depot_origin="Dehradun",
            target_district="Chamoli",
        )
        assert req.vehicle_class == VehicleClass.AMBULANCE

        with pytest.raises(ValidationError):
            GovtFleetRegisterRequest(
                license_plate="AB",
                vehicle_class=VehicleClass.HEAVY_TRUCK,
                cargo_capacity_tons=10.0,
                depot_origin="Delhi",
                target_district="Mumbai",
            )
        with pytest.raises(ValidationError):
            GovtFleetRegisterRequest(
                license_plate="DL-01-AB-1234",
                vehicle_class=VehicleClass.HEAVY_TRUCK,
                cargo_capacity_tons=0.0,
                depot_origin="Delhi",
                target_district="Mumbai",
            )

    def test_trip_create_and_route_calculate_bounds(self):
        trip_req = TripCreateRequest(
            origin_name="Delhi NCR Hub",
            dest_name="Mumbai JNPT Hub",
            commodity_type=CommodityType.MEDICINE,
            priority_level=TripPriority.EMERGENCY,
            license_plate="DL-01-XX-9001",
        )
        assert trip_req.commodity_type == CommodityType.MEDICINE

        with pytest.raises(ValidationError):
            RouteCalculateRequest(trip_id=uuid.uuid4(), max_hazard_tolerance=1.5)
