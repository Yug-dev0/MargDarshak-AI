"""Seed the database with Pan-India demo data for development."""

from datetime import datetime, timedelta, timezone

import h3
from geoalchemy2.functions import ST_GeomFromText, ST_MakePoint
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.india_data import (
    INDIA_GRID_CELLS,
    INDIA_ROAD_EDGES,
    INDIA_ROAD_NODES,
    INITIAL_RISK_DATA,
)
from app.models import (
    CommodityType,
    Incident,
    IncidentType,
    RiskLevel,
    RoadNetworkEdge,
    RoadStatus,
    SegmentRiskAssessment,
    SpatialGridCell,
    TripPriority,
    TripStatus,
    User,
    UserRole,
    Vehicle,
    VehicleStatus,
    VehicleTrip,
    VehicleType,
    WeatherTelemetryRecord,
)
from app.risk_engine import classify_hazard

# Backwards-compatible aliases kept for any callers importing NER_* symbols.
NER_GRID_CELLS = INDIA_GRID_CELLS
NER_ROAD_NODES = INDIA_ROAD_NODES
NER_ROAD_EDGES = INDIA_ROAD_EDGES


def _h3_boundary_to_wkt(h3_index: str) -> str:
    """Convert an H3 index to a WKT POLYGON string."""
    boundary = h3.cell_to_boundary(h3_index)
    # h3 returns (lat, lng) pairs — WKT needs (lng, lat)
    coords = ", ".join(f"{lng} {lat}" for lat, lng in boundary)
    first = boundary[0]
    coords += f", {first[1]} {first[0]}"
    return f"POLYGON(({coords}))"


def _build_linestring_wkt(coords: list[list[float]]) -> str:
    """Build a WKT LINESTRING from a list of [lng, lat] coordinate pairs."""
    points = ", ".join(f"{c[0]} {c[1]}" for c in coords)
    return f"LINESTRING({points})"


def _build_route_wkt(node_ids: list[int]) -> str:
    """Build a WKT LINESTRING from a sequence of node IDs."""
    coords = []
    for nid in node_ids:
        node = INDIA_ROAD_NODES.get(nid)
        if node:
            coords.append(f"{node['lng']} {node['lat']}")
    return f"LINESTRING({', '.join(coords)})"


async def seed_demo_data(db: AsyncSession) -> None:
    """Insert Pan-India demo users, vehicles, incidents, H3 cells, and routes if empty."""

    existing = (await db.execute(select(User.id).limit(1))).first()
    if existing:
        return

    # ── Users ──────────────────────────────────────────────────────────────
    admin = User(
        name="Rajesh Kumar",
        role=UserRole.admin,
        district="New Delhi",
        auth_token="demo-admin-token",
    )
    field_officer_1 = User(
        name="Anita Devi",
        role=UserRole.field_official,
        district="East Khasi Hills",
        auth_token="demo-field-token-1",
    )
    field_officer_2 = User(
        name="Vikram Rawat",
        role=UserRole.field_official,
        district="Chamoli",
        auth_token="demo-field-token-2",
    )
    field_officer_3 = User(
        name="Meera Nair",
        role=UserRole.field_official,
        district="Wayanad",
        auth_token="demo-field-token-3",
    )
    db.add_all([admin, field_officer_1, field_officer_2, field_officer_3])
    await db.flush()

    now = datetime.now(timezone.utc)

    # ── Pan-India Vehicles ─────────────────────────────────────────────────
    vehicles = [
        Vehicle(
            name="IND-TRUCK-DEL01",
            type=VehicleType.truck,
            status=VehicleStatus.active,
            license_plate="DL-01-GC-4401",
            organization="Food Corporation of India",
            depot_origin="Delhi NCR Hub",
            target_district="Mumbai Suburban",
            current_location=ST_MakePoint(77.2090, 28.6139),  # Delhi
            last_ping=now,
        ),
        Vehicle(
            name="IND-FUEL-MUM02",
            type=VehicleType.truck,
            status=VehicleStatus.active,
            license_plate="MH-12-TR-7721",
            organization="Indian Oil Corp",
            depot_origin="Mumbai JNPT Hub",
            target_district="Bengaluru Urban",
            current_location=ST_MakePoint(73.8567, 18.5204),  # Pune
            last_ping=now,
        ),
        Vehicle(
            name="IND-MED-UK03",
            type=VehicleType.ambulance,
            status=VehicleStatus.active,
            license_plate="UK-07-EM-1082",
            organization="NHM Medical Logistics",
            depot_origin="Dehradun",
            target_district="Chamoli",
            current_location=ST_MakePoint(78.0322, 30.3165),  # Dehradun
            last_ping=now,
        ),
        Vehicle(
            name="IND-UTIL-KER04",
            type=VehicleType.utility,
            status=VehicleStatus.active,
            license_plate="KL-12-ND-5509",
            organization="NDRF Disaster Response",
            depot_origin="Bengaluru Hub",
            target_district="Wayanad",
            current_location=ST_MakePoint(76.6394, 12.2958),  # Mysuru
            last_ping=now,
        ),
        Vehicle(
            name="IND-TRUCK-OD05",
            type=VehicleType.truck,
            status=VehicleStatus.active,
            license_plate="WB-02-FC-8890",
            organization="Central Warehousing Corp",
            depot_origin="Kolkata Hub",
            target_district="Visakhapatnam",
            current_location=ST_MakePoint(85.8245, 20.2961),  # Bhubaneswar
            last_ping=now,
        ),
        Vehicle(
            name="NER-TRUCK-AS06",
            type=VehicleType.truck,
            status=VehicleStatus.active,
            license_plate="AS-01-X-1234",
            organization="Food Corporation of India",
            depot_origin="Guwahati Hub",
            target_district="East Khasi Hills",
            current_location=ST_MakePoint(91.7362, 26.1445),  # Guwahati
            last_ping=now,
        ),
        Vehicle(
            name="NER-AMB-MN07",
            type=VehicleType.ambulance,
            status=VehicleStatus.active,
            license_plate="MN-01-A-9999",
            organization="NHM Medical Logistics",
            depot_origin="Imphal",
            target_district="Churachandpur",
            current_location=ST_MakePoint(93.9368, 24.8170),  # Imphal
            last_ping=now,
        ),
        Vehicle(
            name="IND-TRUCK-BR08",
            type=VehicleType.truck,
            status=VehicleStatus.active,
            license_plate="BR-01-LG-3140",
            organization="State Supply Chain",
            depot_origin="Patna",
            target_district="Muzaffarpur",
            current_location=ST_MakePoint(85.1376, 25.5941),  # Patna
            last_ping=now,
        ),
    ]
    db.add_all(vehicles)
    await db.flush()

    # ── Pan-India Incidents ────────────────────────────────────────────────
    incidents = [
        Incident(
            type=IncidentType.landslide,
            location=ST_MakePoint(79.5660, 30.5506),  # Joshimath / Chamoli, Uttarakhand
            description="Active Himalayan rockslide blocking NH-7 near Joshimath (Chamoli). "
            "BRO clearance equipment mobilized.",
            status="open",
            reported_by=field_officer_2.id,
            created_at=now,
        ),
        Incident(
            type=IncidentType.landslide,
            location=ST_MakePoint(91.5860, 25.6751),  # Umiam / Shillong, Meghalaya
            description="Major landslide blocking NH-6 near Umiam. "
            "Approximately 50m of road covered with debris.",
            status="open",
            reported_by=field_officer_1.id,
            created_at=now,
        ),
        Incident(
            type=IncidentType.road_damage,
            location=ST_MakePoint(76.1320, 11.6854),  # Wayanad, Kerala
            description="Thamarassery ghat hairpin road subsidence on NH-766 (Wayanad). "
            "Heavy freight diverted via Coimbatore NH-544 corridor.",
            status="in_progress",
            reported_by=field_officer_3.id,
            created_at=now,
        ),
        Incident(
            type=IncidentType.flood,
            location=ST_MakePoint(85.3910, 26.1197),  # Muzaffarpur, Bihar
            description="Gandak basin overflow submerging low-lying NH-27 approach near Muzaffarpur.",
            status="open",
            reported_by=admin.id,
            created_at=now,
        ),
        Incident(
            type=IncidentType.flood,
            location=ST_MakePoint(85.8312, 19.8135),  # Puri, Odisha
            description="Coastal storm-surge waterlogging on NH-316 near Puri.",
            status="open",
            reported_by=admin.id,
            created_at=now,
        ),
    ]
    db.add_all(incidents)
    await db.flush()

    # ── Stage 2: Pan-India H3 Spatial Grid Cells ───────────────────────────
    seen_h3: set[str] = set()
    for cell_info in INDIA_GRID_CELLS:
        res = cell_info.get("resolution", 7)
        h3_index = h3.latlng_to_cell(cell_info["lat"], cell_info["lng"], res)
        if h3_index in seen_h3:
            continue
        seen_h3.add(h3_index)

        wkt = _h3_boundary_to_wkt(h3_index)
        grid_cell = SpatialGridCell(
            h3_index=h3_index,
            geom=ST_GeomFromText(wkt, 4326),
            state=cell_info["state"],
            district=cell_info["district"],
            avg_slope_degrees=cell_info["slope"],
            elevation_meters=cell_info["elevation"],
            landslide_susceptibility_base=cell_info["susceptibility"],
        )
        db.add(grid_cell)
        await db.flush()

        risk_data = INITIAL_RISK_DATA.get(cell_info["district"])
        if risk_data:
            ls_score, fl_score, factor = risk_data
            classification = classify_hazard(ls_score, fl_score)
            db.add(SegmentRiskAssessment(
                h3_index=h3_index,
                last_evaluated=now,
                landslide_risk_score=ls_score,
                flood_risk_score=fl_score,
                composite_risk_level=RiskLevel(classification["composite_risk_level"]),
                predicted_blockage_probability=classification["predicted_blockage_probability"],
                primary_contributing_factor=factor,
            ))

        db.add(WeatherTelemetryRecord(
            h3_index=h3_index,
            timestamp=now,
            rainfall_1h_mm=cell_info["slope"] * 0.4 + 4,
            rainfall_24h_mm=cell_info["slope"] * 2.2 + 18,
            soil_saturation_pct=min(cell_info["susceptibility"] * 80 + 15, 100),
            temperature_c=max(4.0, 28 - cell_info["elevation"] * 0.006),
            surface_runoff_rate=cell_info["slope"] * 0.02,
        ))

    await db.flush()

    # ── Stage 3: Pan-India Highway Topology ────────────────────────────────
    for edge_data in INDIA_ROAD_EDGES:
        src, tgt, road_name, road_class, length_km, base_speed, hazard, coords = edge_data
        base_duration = (length_km / base_speed) * 60

        status = RoadStatus.CLEAR
        if hazard >= 0.80:
            status = RoadStatus.BLOCKED
        elif hazard >= 0.50:
            status = RoadStatus.RESTRICTED

        wkt = _build_linestring_wkt(coords)
        db.add(RoadNetworkEdge(
            source_node=src,
            target_node=tgt,
            road_name=road_name,
            road_class=road_class,
            length_km=length_km,
            base_speed_kmh=base_speed,
            base_duration_min=round(base_duration, 1),
            is_active=True,
            current_status=status,
            current_hazard_penalty=hazard,
            geom=ST_GeomFromText(wkt, 4326),
        ))

        reverse_coords = list(reversed(coords))
        reverse_wkt = _build_linestring_wkt(reverse_coords)
        db.add(RoadNetworkEdge(
            source_node=tgt,
            target_node=src,
            road_name=road_name,
            road_class=road_class,
            length_km=length_km,
            base_speed_kmh=base_speed,
            base_duration_min=round(base_duration, 1),
            is_active=True,
            current_status=status,
            current_hazard_penalty=hazard,
            geom=ST_GeomFromText(reverse_wkt, 4326),
        ))

    await db.flush()

    # ── Stage 3: Pan-India Active Fleet Trips ──────────────────────────────
    trips = [
        # 1. Western Freight Spine: Delhi NCR → Mumbai JNPT
        VehicleTrip(
            vehicle_id=vehicles[0].id,
            origin_name="Delhi NCR Hub",
            origin_coords=ST_MakePoint(77.2090, 28.6139),
            dest_name="Mumbai JNPT Hub",
            dest_coords=ST_MakePoint(72.8777, 19.0760),
            commodity_type=CommodityType.FOOD_GRAINS,
            priority_level=TripPriority.HIGH_PRIORITY,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([34, 35, 42, 43, 44, 45]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([34, 35, 42, 43, 44, 45]), 4326),
            estimated_arrival=now + timedelta(hours=22),
        ),
        # 2. Deccan Spine: Mumbai JNPT → Bengaluru Hub
        VehicleTrip(
            vehicle_id=vehicles[1].id,
            origin_name="Mumbai JNPT Hub",
            origin_coords=ST_MakePoint(72.8777, 19.0760),
            dest_name="Bengaluru Hub",
            dest_coords=ST_MakePoint(77.5946, 12.9716),
            commodity_type=CommodityType.FUEL,
            priority_level=TripPriority.STANDARD,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([45, 46, 54]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([45, 46, 54]), 4326),
            estimated_arrival=now + timedelta(hours=16),
        ),
        # 3. Himalayan Relief: Dehradun → Joshimath (NH-7 hazard corridor)
        VehicleTrip(
            vehicle_id=vehicles[2].id,
            origin_name="Dehradun",
            origin_coords=ST_MakePoint(78.0322, 30.3165),
            dest_name="Joshimath",
            dest_coords=ST_MakePoint(79.5660, 30.5506),
            commodity_type=CommodityType.MEDICINE,
            priority_level=TripPriority.EMERGENCY,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([38, 39]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([38, 39]), 4326),
            estimated_arrival=now + timedelta(hours=9),
        ),
        # 4. Western Ghats Bypass: Bengaluru → Kochi (rerouted around Wayanad via Coimbatore)
        VehicleTrip(
            vehicle_id=vehicles[3].id,
            origin_name="Bengaluru Hub",
            origin_coords=ST_MakePoint(77.5946, 12.9716),
            dest_name="Kochi",
            dest_coords=ST_MakePoint(76.2673, 9.9312),
            commodity_type=CommodityType.GENERAL,
            priority_level=TripPriority.HIGH_PRIORITY,
            status=TripStatus.REROUTED,
            original_route_geom=ST_GeomFromText(_build_route_wkt([54, 56, 57, 58, 59]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([54, 60, 59]), 4326),
            estimated_arrival=now + timedelta(hours=10),
            last_rerouted_at=now - timedelta(minutes=35),
        ),
        # 5. East Coast Corridor: Kolkata → Visakhapatnam
        VehicleTrip(
            vehicle_id=vehicles[4].id,
            origin_name="Kolkata Hub",
            origin_coords=ST_MakePoint(88.3639, 22.5726),
            dest_name="Visakhapatnam",
            dest_coords=ST_MakePoint(83.2185, 17.6868),
            commodity_type=CommodityType.FOOD_GRAINS,
            priority_level=TripPriority.STANDARD,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([25, 26, 53]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([25, 26, 53]), 4326),
            estimated_arrival=now + timedelta(hours=15),
        ),
        # 6. North-East Corridor: Guwahati → Shillong (NH-6 hazard)
        VehicleTrip(
            vehicle_id=vehicles[5].id,
            origin_name="Guwahati Hub",
            origin_coords=ST_MakePoint(91.7362, 26.1445),
            dest_name="Shillong",
            dest_coords=ST_MakePoint(91.8933, 25.5788),
            commodity_type=CommodityType.FUEL,
            priority_level=TripPriority.HIGH_PRIORITY,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([1, 24, 3]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([1, 24, 3]), 4326),
            estimated_arrival=now + timedelta(hours=3),
        ),
        # 7. North-East Medical: Guwahati → Imphal
        VehicleTrip(
            vehicle_id=vehicles[6].id,
            origin_name="Guwahati Hub",
            origin_coords=ST_MakePoint(91.7362, 26.1445),
            dest_name="Imphal",
            dest_coords=ST_MakePoint(93.9368, 24.8170),
            commodity_type=CommodityType.MEDICINE,
            priority_level=TripPriority.EMERGENCY,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([1, 5, 17, 10, 9, 8]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([1, 5, 17, 10, 9, 8]), 4326),
            estimated_arrival=now + timedelta(hours=12),
        ),
        # 8. Gangetic Flood Relief: Kolkata → Patna → Muzaffarpur
        VehicleTrip(
            vehicle_id=vehicles[7].id,
            origin_name="Kolkata Hub",
            origin_coords=ST_MakePoint(88.3639, 22.5726),
            dest_name="Muzaffarpur",
            dest_coords=ST_MakePoint(85.3910, 26.1197),
            commodity_type=CommodityType.FOOD_GRAINS,
            priority_level=TripPriority.HIGH_PRIORITY,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(_build_route_wkt([25, 28, 29]), 4326),
            current_active_route=ST_GeomFromText(_build_route_wkt([25, 28, 29]), 4326),
            estimated_arrival=now + timedelta(hours=11),
        ),
    ]
    db.add_all(trips)
    await db.flush()
    await db.commit()
    print("✅ Pan-India demo data seeded successfully (H3 grid + NH topology + active fleet).")
