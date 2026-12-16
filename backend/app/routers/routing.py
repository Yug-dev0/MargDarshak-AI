"""Stage 3 Routing API — Dynamic route calculation and fleet status endpoints."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from geoalchemy2.functions import ST_AsGeoJSON, ST_GeomFromGeoJSON, ST_MakePoint, ST_X, ST_Y
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.india_data import INDIA_ROAD_NODES
from app.models import (
    RoadNetworkEdge,
    RoadStatus,
    RerouteLog,
    SegmentRiskAssessment,
    TripStatus,
    Vehicle,
    VehicleStatus,
    VehicleTrip,
    VehicleType,
)
from app.routing_engine import DynamicGraphRouter
from app.schemas import (
    FleetStatusResponse,
    FleetTripResponse,
    RouteCalculateRequest,
    RouteCalculateResponse,
    RouteGeoJSON,
    TripCreateRequest,
    TripStatusUpdateRequest,
    TurnByTurnStep,
)
from app.websocket import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/routing", tags=["routing"])


# ── Helper: Build the graph from DB ───────────────────────────────────────────


async def _build_router_from_db(db: AsyncSession) -> DynamicGraphRouter:
    """Load all road network edges from DB and build the graph."""
    stmt = select(
        RoadNetworkEdge.edge_id,
        RoadNetworkEdge.source_node,
        RoadNetworkEdge.target_node,
        RoadNetworkEdge.road_name,
        RoadNetworkEdge.road_class,
        RoadNetworkEdge.length_km,
        RoadNetworkEdge.base_speed_kmh,
        RoadNetworkEdge.base_duration_min,
        RoadNetworkEdge.is_active,
        RoadNetworkEdge.current_status,
        RoadNetworkEdge.current_hazard_penalty,
        ST_AsGeoJSON(RoadNetworkEdge.geom).label("geojson"),
    )
    rows = (await db.execute(stmt)).all()

    edges = []
    for row in rows:
        geom = json.loads(row.geojson)
        status = row.current_status
        if isinstance(status, RoadStatus):
            status = status.value

        edges.append({
            "edge_id": row.edge_id,
            "source_node": row.source_node,
            "target_node": row.target_node,
            "road_name": row.road_name or "",
            "road_class": row.road_class or "",
            "length_km": row.length_km,
            "base_speed_kmh": row.base_speed_kmh,
            "base_duration_min": row.base_duration_min,
            "is_active": row.is_active,
            "current_status": status,
            "current_hazard_penalty": row.current_hazard_penalty or 0.0,
            "coordinates": geom.get("coordinates", []),
        })

    # Build node index from edges + Pan-India highway hubs
    from app.india_data import INDIA_ROAD_NODES
    nodes = {
        nid: {"name": info["name"], "lng": info["lng"], "lat": info["lat"]}
        for nid, info in INDIA_ROAD_NODES.items()
    }

    graph_router = DynamicGraphRouter()
    graph_router.build_graph(edges, nodes)
    return graph_router


async def _get_blocked_edge_ids(db: AsyncSession) -> list[int]:
    """Get edge IDs currently marked as BLOCKED."""
    stmt = select(RoadNetworkEdge.edge_id).where(
        RoadNetworkEdge.current_status == RoadStatus.BLOCKED
    )
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows)


async def _get_hazard_penalties(db: AsyncSession) -> dict[int, float]:
    """Build edge_id → hazard_penalty map from CRITICAL/HIGH risk cells using PostGIS intersection."""
    from sqlalchemy import func
    from app.models import SpatialGridCell

    stmt = (
        select(
            RoadNetworkEdge.edge_id,
            func.max(SegmentRiskAssessment.landslide_risk_score + SegmentRiskAssessment.flood_risk_score).label("max_risk")
        )
        .join(SpatialGridCell, func.ST_Intersects(RoadNetworkEdge.geom, SpatialGridCell.geom))
        .join(SegmentRiskAssessment, SegmentRiskAssessment.h3_index == SpatialGridCell.h3_index)
        .where(SegmentRiskAssessment.composite_risk_level.in_(["CRITICAL", "HIGH"]))
        .group_by(RoadNetworkEdge.edge_id)
    )

    rows = (await db.execute(stmt)).all()

    edge_penalties: dict[int, float] = {}
    for row in rows:
        penalty = min(row.max_risk / 2.0, 1.0)
        edge_penalties[row.edge_id] = penalty

    return edge_penalties


def _geom_to_geojson(geojson_str: str | None) -> RouteGeoJSON | None:
    """Parse a PostGIS GeoJSON string into a RouteGeoJSON schema."""
    if not geojson_str:
        return None
    try:
        geom = json.loads(geojson_str)
        return RouteGeoJSON(
            type=geom.get("type", "LineString"),
            coordinates=geom.get("coordinates", []),
        )
    except (json.JSONDecodeError, KeyError):
        return None


# ── Endpoint 1: Calculate / Recalculate Route ────────────────────────────────


@router.post("/calculate-route", response_model=RouteCalculateResponse)
async def calculate_route(
    payload: RouteCalculateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Calculate or recalculate the optimal route for a vehicle trip."""
    return await recalculate_trip_route(
        payload.trip_id,
        payload.avoid_hazards,
        db,
        max_hazard_tolerance=payload.max_hazard_tolerance,
    )


async def recalculate_trip_route(
    trip_id: str | uuid.UUID,
    avoid_hazards: bool,
    db: AsyncSession,
    ai_reasoning: str | None = None,
    max_hazard_tolerance: float = 0.60,
) -> RouteCalculateResponse:
    """Core logic to fetch trip, rebuild graph, calculate optimal path, and notify."""
    # 1. Fetch the trip
    trip = await db.get(VehicleTrip, trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    # 2. Build the routing graph
    graph_router = await _build_router_from_db(db)

    # 3. Gather dynamic cost inputs
    if avoid_hazards:
        blocked_ids = await _get_blocked_edge_ids(db)
        hazard_penalties = await _get_hazard_penalties(db)
        # Treat segments whose hazard penalty exceeds max_hazard_tolerance as impassable
        intolerable = [
            eid for eid, pen in hazard_penalties.items() if pen > max_hazard_tolerance
        ]
        blocked_ids = list(set(blocked_ids) | set(intolerable))
    else:
        blocked_ids = []
        hazard_penalties = {}

    # 4. Apply dynamic costs
    graph_router.apply_dynamic_costs(
        blocked_edge_ids=blocked_ids,
        hazard_penalties=hazard_penalties,
    )

    # 5. Find origin and destination nodes
    origin_geojson = (await db.execute(
        select(ST_AsGeoJSON(trip.origin_coords))
    )).scalar()
    dest_geojson = (await db.execute(
        select(ST_AsGeoJSON(trip.dest_coords))
    )).scalar()

    origin_geom = json.loads(origin_geojson)
    dest_geom = json.loads(dest_geojson)

    origin_node = graph_router.find_nearest_node(
        origin_geom["coordinates"][0], origin_geom["coordinates"][1]
    )
    dest_node = graph_router.find_nearest_node(
        dest_geom["coordinates"][0], dest_geom["coordinates"][1]
    )

    if origin_node is None or dest_node is None:
        raise HTTPException(status_code=400, detail="Could not locate origin/destination on road network")

    # 6. Compute optimal route
    result = graph_router.compute_optimal_route(origin_node, dest_node)
    if result is None:
        return RouteCalculateResponse(
            status="NO_ROUTE_FOUND",
            total_distance_km=0,
            estimated_duration_min=0,
            route_geojson=RouteGeoJSON(coordinates=[]),
            turn_by_turn_instructions=[],
        )

    # 7. Generate turn-by-turn instructions
    instructions = graph_router.generate_turn_by_turn(result["path_nodes"])

    # 8. Determine whether this is a hazard reroute or baseline/revert calculation
    now = datetime.now(timezone.utc)
    previous_duration: float | None = result.get("baseline_duration_min")
    delay: float | None = None
    status_str = "ROUTE_CALCULATED"

    if trip.current_active_route is not None and avoid_hazards:
        if previous_duration is None and trip.estimated_arrival:
            remaining_min = (trip.estimated_arrival - now).total_seconds() / 60
            previous_duration = round(abs(remaining_min), 1) if remaining_min else None
        status_str = "REROUTED_SUCCESSFULLY"
        if previous_duration is not None:
            delay = round(result["estimated_duration_min"] - previous_duration, 1)

    # 9. Update trip record
    new_eta = now + timedelta(minutes=result["estimated_duration_min"])
    route_geojson_str = json.dumps(result["route_geojson"])

    trip.current_active_route = ST_GeomFromGeoJSON(route_geojson_str)
    if trip.original_route_geom is None:
        trip.original_route_geom = ST_GeomFromGeoJSON(route_geojson_str)

    old_eta = trip.estimated_arrival
    trip.estimated_arrival = new_eta

    if not avoid_hazards:
        trip.status = TripStatus.IN_TRANSIT
        trip.last_rerouted_at = None
    elif status_str == "REROUTED_SUCCESSFULLY":
        trip.status = TripStatus.REROUTED
        trip.last_rerouted_at = now

        # 10. Log the reroute event
        delay_min = int(round(delay)) if delay is not None else None
        log = RerouteLog(
            trip_id=trip.trip_id,
            trigger_reason="HAZARD_AVOIDANCE",
            old_eta=old_eta,
            new_eta=new_eta,
            delay_variance_minutes=delay_min,
        )
        db.add(log)

        # 10.5 Dispatch Reroute Alert
        from app.alert_dispatcher import alert_dispatcher

        msg = f"Vehicle {trip.vehicle_id} rerouted. Delay: {delay_min or 0} mins."
        if ai_reasoning:
            msg += f" AI Rationale: {ai_reasoning}"

        try:
            await alert_dispatcher.process_event(
                {
                    "event_type": "IMMEDIATE_REROUTE",
                    "severity": "CRITICAL",
                    "message": msg,
                    "trip_id": str(trip.trip_id),
                    "vehicle_id": str(trip.vehicle_id),
                    "source": "routing_engine",
                },
                db=db,
            )
        except Exception as exc:
            logger.warning("[Routing] Failed to persist reroute alert: %s", exc)

    await db.flush()

    # 11. Broadcast reroute alert via WebSocket
    vehicle = await db.get(Vehicle, trip.vehicle_id)
    vehicle_name = vehicle.name if vehicle else "Unknown"

    await manager.broadcast({
        "event": "reroute_alert",
        "data": {
            "trip_id": str(trip.trip_id),
            "vehicle_id": str(trip.vehicle_id),
            "vehicle_name": vehicle_name,
            "commodity_type": trip.commodity_type.value if trip.commodity_type else "GENERAL",
            "status": status_str,
            "new_distance_km": result["total_distance_km"],
            "new_duration_min": result["estimated_duration_min"],
            "delay_minutes": int(delay) if delay else 0,
            "avoided_hazards": result["bypassed_blocked_count"],
            "new_eta": new_eta.isoformat(),
            "route_geojson": result["route_geojson"],
            "timestamp": now.isoformat(),
        },
    })

    return RouteCalculateResponse(
        status=status_str,
        total_distance_km=result["total_distance_km"],
        estimated_duration_min=result["estimated_duration_min"],
        previous_duration_min=previous_duration,
        delay_minutes=delay,
        avoided_hazards_count=result["bypassed_blocked_count"],
        route_geojson=RouteGeoJSON(**result["route_geojson"]),
        turn_by_turn_instructions=[
            TurnByTurnStep(**step) for step in instructions
        ],
    )


# ── Endpoint 2: Fleet Status Feed ────────────────────────────────────────────


@router.get("/fleet-status", response_model=FleetStatusResponse)
async def get_fleet_status(db: AsyncSession = Depends(get_db)):
    """Return the status of all active fleet trips for the command center."""
    stmt = (
        select(
            VehicleTrip.trip_id,
            VehicleTrip.vehicle_id,
            VehicleTrip.origin_name,
            VehicleTrip.dest_name,
            VehicleTrip.commodity_type,
            VehicleTrip.priority_level,
            VehicleTrip.status,
            VehicleTrip.estimated_arrival,
            VehicleTrip.last_rerouted_at,
            ST_Y(VehicleTrip.origin_coords).label("origin_lat"),
            ST_X(VehicleTrip.origin_coords).label("origin_lng"),
            ST_Y(VehicleTrip.dest_coords).label("dest_lat"),
            ST_X(VehicleTrip.dest_coords).label("dest_lng"),
            ST_AsGeoJSON(VehicleTrip.original_route_geom).label("original_route_json"),
            ST_AsGeoJSON(VehicleTrip.current_active_route).label("current_route_json"),
            Vehicle.name.label("vehicle_name"),
            Vehicle.license_plate.label("license_plate"),
            Vehicle.organization.label("organization"),
        )
        .outerjoin(Vehicle, Vehicle.id == VehicleTrip.vehicle_id)
        .where(VehicleTrip.status.in_([
            TripStatus.IN_TRANSIT,
            TripStatus.REROUTED,
            TripStatus.PENDING,
        ]))
    )
    rows = (await db.execute(stmt)).all()

    # Batch-load the latest reroute delay for all rerouted trips in one query.
    rerouted_trip_ids = [r.trip_id for r in rows if r.status == TripStatus.REROUTED]
    delay_by_trip: dict[uuid.UUID, int | None] = {}
    if rerouted_trip_ids:
        log_stmt = (
            select(RerouteLog.trip_id, RerouteLog.delay_variance_minutes)
            .where(RerouteLog.trip_id.in_(rerouted_trip_ids))
            .order_by(RerouteLog.trip_id, RerouteLog.created_at.desc())
        )
        for tid, delay_val in (await db.execute(log_stmt)).all():
            if tid not in delay_by_trip:
                delay_by_trip[tid] = delay_val

    trip_responses = []
    rerouted_count = 0
    emergency_count = 0

    for row in rows:
        if row.status == TripStatus.REROUTED:
            rerouted_count += 1
        if row.priority_level and row.priority_level.value == "EMERGENCY":
            emergency_count += 1

        commodity = row.commodity_type.value if row.commodity_type else "GENERAL"
        priority = row.priority_level.value if row.priority_level else "STANDARD"
        status = row.status.value if row.status else "IN_TRANSIT"

        trip_responses.append(FleetTripResponse(
            trip_id=row.trip_id,
            vehicle_id=row.vehicle_id,
            vehicle_name=row.vehicle_name or "Unknown",
            license_plate=row.license_plate,
            organization=row.organization,
            origin_name=row.origin_name,
            dest_name=row.dest_name,
            origin_lat=row.origin_lat,
            origin_lng=row.origin_lng,
            dest_lat=row.dest_lat,
            dest_lng=row.dest_lng,
            commodity_type=commodity,
            priority_level=priority,
            status=status,
            estimated_arrival=row.estimated_arrival,
            last_rerouted_at=row.last_rerouted_at,
            delay_minutes=delay_by_trip.get(row.trip_id),
            original_route=_geom_to_geojson(row.original_route_json),
            current_route=_geom_to_geojson(row.current_route_json),
        ))

    return FleetStatusResponse(
        active_trips=trip_responses,
        total_active=len(trip_responses),
        rerouted_count=rerouted_count,
        emergency_count=emergency_count,
    )


def _resolve_hub_coords(place_name: str) -> tuple[float, float] | None:
    """Resolve a city/hub name against INDIA_ROAD_NODES (returns (lng, lat))."""
    q = place_name.strip().lower()
    if not q:
        return None
    for node in INDIA_ROAD_NODES.values():
        name = node["name"].lower()
        if name == q or q in name or name.split()[0] in q:
            return (float(node["lng"]), float(node["lat"]))
    return None


@router.get("/hubs")
async def list_highway_hubs():
    """Return the Pan-India National Highway hub directory for dispatch forms."""
    return {
        "hubs": [
            {"id": nid, "name": info["name"], "lat": info["lat"], "lng": info["lng"]}
            for nid, info in sorted(INDIA_ROAD_NODES.items())
        ]
    }


@router.post("/trips", response_model=FleetTripResponse, status_code=201)
async def create_trip(
    payload: TripCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create and dispatch a new shipment trip, computing its initial A* route."""
    if payload.origin_lat is not None and payload.origin_lng is not None:
        o_lng, o_lat = payload.origin_lng, payload.origin_lat
    else:
        resolved = _resolve_hub_coords(payload.origin_name)
        if not resolved:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown origin '{payload.origin_name}'. Provide coordinates or select a listed hub.",
            )
        o_lng, o_lat = resolved

    if payload.dest_lat is not None and payload.dest_lng is not None:
        d_lng, d_lat = payload.dest_lng, payload.dest_lat
    else:
        resolved = _resolve_hub_coords(payload.dest_name)
        if not resolved:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown destination '{payload.dest_name}'. Provide coordinates or select a listed hub.",
            )
        d_lng, d_lat = resolved

    vehicle = None
    if payload.vehicle_id is not None:
        vehicle = await db.get(Vehicle, payload.vehicle_id)
        if vehicle is None:
            raise HTTPException(status_code=404, detail="Vehicle not found")
    elif payload.license_plate:
        plate = payload.license_plate.strip().upper()
        vehicle = (
            await db.execute(select(Vehicle).where(Vehicle.license_plate == plate))
        ).scalar_one_or_none()
        if vehicle is None:
            vehicle = Vehicle(
                name=plate,
                type=VehicleType.truck,
                status=VehicleStatus.active,
                license_plate=plate,
                organization=payload.organization or "MargDarshak Logistics",
                depot_origin=payload.origin_name,
                target_district=payload.dest_name,
                current_location=ST_MakePoint(o_lng, o_lat),
                last_ping=datetime.now(timezone.utc),
            )
            db.add(vehicle)
            await db.flush()
    else:
        raise HTTPException(
            status_code=422,
            detail="Provide either vehicle_id or license_plate to dispatch a shipment.",
        )

    # Compute initial route via graph router if edges exist
    graph_router = await _build_router_from_db(db)
    blocked_ids = await _get_blocked_edge_ids(db)
    hazard_penalties = await _get_hazard_penalties(db)
    graph_router.apply_dynamic_costs(
        blocked_edge_ids=blocked_ids,
        hazard_penalties=hazard_penalties,
    )

    origin_node = graph_router.find_nearest_node(o_lng, o_lat)
    dest_node = graph_router.find_nearest_node(d_lng, d_lat)
    route_result = (
        graph_router.compute_optimal_route(origin_node, dest_node)
        if origin_node is not None and dest_node is not None
        else None
    )

    now = datetime.now(timezone.utc)
    if route_result:
        route_geojson = route_result["route_geojson"]
        eta = now + timedelta(minutes=route_result["estimated_duration_min"])
    else:
        route_geojson = {
            "type": "LineString",
            "coordinates": [[o_lng, o_lat], [d_lng, d_lat]],
        }
        eta = now + timedelta(hours=6)

    route_json_str = json.dumps(route_geojson)
    trip = VehicleTrip(
        vehicle_id=vehicle.id,
        origin_name=payload.origin_name.strip(),
        origin_coords=ST_MakePoint(o_lng, o_lat),
        dest_name=payload.dest_name.strip(),
        dest_coords=ST_MakePoint(d_lng, d_lat),
        commodity_type=payload.commodity_type,
        priority_level=payload.priority_level,
        status=TripStatus.IN_TRANSIT,
        original_route_geom=ST_GeomFromGeoJSON(route_json_str),
        current_active_route=ST_GeomFromGeoJSON(route_json_str),
        estimated_arrival=eta,
    )
    db.add(trip)
    await db.commit()
    await db.refresh(trip)

    await manager.broadcast({
        "event": "fleet_update",
        "data": {"trip_id": str(trip.trip_id), "vehicle_id": str(vehicle.id)},
    })

    return FleetTripResponse(
        trip_id=trip.trip_id,
        vehicle_id=vehicle.id,
        vehicle_name=vehicle.name,
        license_plate=vehicle.license_plate,
        organization=vehicle.organization,
        origin_name=trip.origin_name,
        dest_name=trip.dest_name,
        origin_lat=o_lat,
        origin_lng=o_lng,
        dest_lat=d_lat,
        dest_lng=d_lng,
        commodity_type=trip.commodity_type.value,
        priority_level=trip.priority_level.value,
        status=trip.status.value,
        estimated_arrival=trip.estimated_arrival,
        last_rerouted_at=trip.last_rerouted_at,
        delay_minutes=None,
        original_route=RouteGeoJSON(**route_geojson),
        current_route=RouteGeoJSON(**route_geojson),
    )


@router.patch("/trips/{trip_id}/status")
async def update_trip_status(
    trip_id: uuid.UUID,
    payload: TripStatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Transition a trip's status (e.g. halt to PENDING, resume IN_TRANSIT, or COMPLETE)."""
    trip = await db.get(VehicleTrip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")

    trip.status = payload.status
    await db.commit()

    await manager.broadcast({
        "event": "fleet_update",
        "data": {"trip_id": str(trip.trip_id), "status": payload.status.value},
    })
    return {"trip_id": str(trip.trip_id), "status": payload.status.value}


async def _resolve_trip(db: AsyncSession, identifier: str) -> VehicleTrip | None:
    """Resolve a trip by UUID or by associated vehicle license plate."""
    try:
        parsed_id = uuid.UUID(identifier)
        stmt = select(VehicleTrip).where(VehicleTrip.trip_id == parsed_id)
        return (await db.execute(stmt)).scalar_one_or_none()
    except ValueError:
        stmt = (
            select(VehicleTrip)
            .join(Vehicle, Vehicle.id == VehicleTrip.vehicle_id)
            .where(Vehicle.license_plate == identifier.strip().upper())
            .order_by(VehicleTrip.last_rerouted_at.desc().nullslast())
            .limit(1)
        )
        return (await db.execute(stmt)).scalar_one_or_none()


# ── Endpoint 3: Live Trip Status Explanation ──────────────────────────────────

@router.get("/fleet-status/{trip_id}/explanation")
async def get_fleet_status_explanation(
    trip_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Build a human-readable operational status summary from live trip and reroute data."""
    trip = await _resolve_trip(db, trip_id)
    if not trip:
        return {
            "trip_id": trip_id,
            "explanation": (
                f"Trip {trip_id} is being monitored on the regional network. "
                "No active disruption alerts are currently attached to this identifier."
            ),
        }

    latest_log = (
        await db.execute(
            select(RerouteLog)
            .where(RerouteLog.trip_id == trip.trip_id)
            .order_by(RerouteLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    commodity = trip.commodity_type.value.replace("_", " ").title() if trip.commodity_type else "General"
    eta_str = trip.estimated_arrival.strftime("%d %b %H:%M UTC") if trip.estimated_arrival else "pending"
    status_label = trip.status.value.replace("_", " ") if trip.status else "IN TRANSIT"

    if trip.status == TripStatus.REROUTED and latest_log:
        delay = latest_log.delay_variance_minutes or 0
        reason = latest_log.trigger_reason.replace("_", " ").lower()
        explanation = (
            f"Shipment ({commodity}) from {trip.origin_name} to {trip.dest_name} is currently {status_label}.\n\n"
            f"Trigger: {reason}. Dynamic A* routing bypassed the disrupted segment "
            f"(schedule variance: {delay:+d} min). Revised ETA: {eta_str}."
        )
    else:
        explanation = (
            f"Shipment ({commodity}) from {trip.origin_name} to {trip.dest_name} is {status_label}.\n\n"
            f"Priority: {trip.priority_level.value if trip.priority_level else 'STANDARD'}. "
            f"Estimated arrival: {eta_str}. No critical corridor blockages on the active route."
        )

    return {"trip_id": str(trip.trip_id), "explanation": explanation}


# ── Endpoint 4: AI Dynamic Route Alternatives (Groq Integration) ──────────────

@router.get("/trip/{trip_id}/alternatives")
async def get_trip_alternatives(trip_id: str, db: AsyncSession = Depends(get_db)):
    """
    Uses the Groq API (Qwen model) to generate dynamic, realistic route 
    alternatives based on the trip's origin, destination, and current conditions.
    """
    from app.services.llm_routing import generate_alternative_routes

    trip = await _resolve_trip(db, trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    origin = trip.origin_name or "Unknown Origin"
    dest = trip.dest_name or "Unknown Destination"
    commodity = trip.commodity_type.value if trip.commodity_type else "General Supplies"

    latest_log = (
        await db.execute(
            select(RerouteLog)
            .where(RerouteLog.trip_id == trip.trip_id)
            .order_by(RerouteLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    blockage_reason = (
        f"a {latest_log.trigger_reason.replace('_', ' ').lower()} disruption on the primary highway"
        if latest_log and latest_log.trigger_reason
        else "a severe landslide or flood blocking the primary highway"
    )

    alternatives = await generate_alternative_routes(
        origin_name=origin,
        dest_name=dest,
        commodity=commodity,
        blockage_reason=blockage_reason,
    )

    return {"trip_id": str(trip.trip_id), "alternatives": alternatives}


@router.get("/add-demo-trips")
async def add_demo_trips(db: AsyncSession = Depends(get_db)):
    """Generate additional simulated Pan-India trips."""
    from app.india_data import INDIA_ROAD_NODES
    from app.seed import _build_route_wkt
    from app.models import Vehicle, VehicleTrip, VehicleType, VehicleStatus, CommodityType, TripPriority, TripStatus
    from datetime import datetime, timedelta, timezone
    from geoalchemy2.functions import ST_GeomFromText, ST_MakePoint
    import random

    now = datetime.now(timezone.utc)
    
    # Check if extra trips already exist
    stmt = select(VehicleTrip.trip_id)
    existing_count = len((await db.execute(stmt)).all())
    if existing_count >= 14:
        return {"status": "already_seeded", "count": existing_count}

    # Fetch existing vehicles to attach trips to
    v_stmt = select(Vehicle).limit(8)
    vehicles = (await db.execute(v_stmt)).scalars().all()
    if not vehicles:
        return {"status": "error", "message": "No vehicles found to attach trips to."}

    new_trips = []

    # 4 REROUTED TRIPS across India
    rerouted_pairs = [
        (36, 37, [36, 37]),          # Chandigarh -> Shimla
        (45, 54, [45, 46, 54]),      # Mumbai -> Bengaluru
        (26, 27, [26, 27]),          # Bhubaneswar -> Puri
        (1, 3, [1, 2, 3]),           # Guwahati -> Shillong Bypass
    ]
    for i, (orig_id, dest_id, path_ids) in enumerate(rerouted_pairs):
        origin_node = INDIA_ROAD_NODES[orig_id]
        dest_node = INDIA_ROAD_NODES[dest_id]
        route_wkt = _build_route_wkt(path_ids)
        new_trips.append(VehicleTrip(
            vehicle_id=vehicles[i % len(vehicles)].id,
            origin_name=origin_node["name"],
            origin_coords=ST_MakePoint(origin_node["lng"], origin_node["lat"]),
            dest_name=dest_node["name"],
            dest_coords=ST_MakePoint(dest_node["lng"], dest_node["lat"]),
            commodity_type=random.choice([CommodityType.GENERAL, CommodityType.FOOD_GRAINS]),
            priority_level=TripPriority.STANDARD,
            status=TripStatus.REROUTED,
            original_route_geom=ST_GeomFromText(route_wkt, 4326),
            current_active_route=ST_GeomFromText(route_wkt, 4326),
            estimated_arrival=now + timedelta(hours=random.randint(2, 12)),
            last_rerouted_at=now - timedelta(minutes=random.randint(15, 60)),
        ))

    # 3 ON THE WAY TRIPS across India
    transit_pairs = [
        (51, 55, [51, 52, 55]),      # Hyderabad -> Chennai
        (34, 36, [34, 36]),          # Delhi NCR -> Chandigarh
        (13, 11, [13, 11]),          # Agartala -> Silchar
    ]
    for i, (orig_id, dest_id, path_ids) in enumerate(transit_pairs):
        origin_node = INDIA_ROAD_NODES[orig_id]
        dest_node = INDIA_ROAD_NODES[dest_id]
        route_wkt = _build_route_wkt(path_ids)
        new_trips.append(VehicleTrip(
            vehicle_id=vehicles[(i + 1) % len(vehicles)].id,
            origin_name=origin_node["name"],
            origin_coords=ST_MakePoint(origin_node["lng"], origin_node["lat"]),
            dest_name=dest_node["name"],
            dest_coords=ST_MakePoint(dest_node["lng"], dest_node["lat"]),
            commodity_type=random.choice([CommodityType.FUEL, CommodityType.GENERAL]),
            priority_level=TripPriority.STANDARD,
            status=TripStatus.IN_TRANSIT,
            original_route_geom=ST_GeomFromText(route_wkt, 4326),
            current_active_route=ST_GeomFromText(route_wkt, 4326),
            estimated_arrival=now + timedelta(hours=random.randint(3, 14)),
        ))

    # 1 EMERGENCY TRIP (Jammu -> Srinagar NH-44)
    origin_node = INDIA_ROAD_NODES[40]
    dest_node = INDIA_ROAD_NODES[41]
    route_wkt = _build_route_wkt([40, 41])
    new_trips.append(VehicleTrip(
        vehicle_id=vehicles[2 % len(vehicles)].id,
        origin_name=origin_node["name"],
        origin_coords=ST_MakePoint(origin_node["lng"], origin_node["lat"]),
        dest_name=dest_node["name"],
        dest_coords=ST_MakePoint(dest_node["lng"], dest_node["lat"]),
        commodity_type=CommodityType.MEDICINE,
        priority_level=TripPriority.EMERGENCY,
        status=TripStatus.IN_TRANSIT,
        original_route_geom=ST_GeomFromText(route_wkt, 4326),
        current_active_route=ST_GeomFromText(route_wkt, 4326),
        estimated_arrival=now + timedelta(hours=7),
    ))

    db.add_all(new_trips)
    await db.commit()
    
    return {"status": "success", "added_count": len(new_trips)}
