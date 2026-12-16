"""Incident reporting endpoints — create, list, update status, and sync deferred photos."""

import logging
import os
import uuid as uuid_lib
from datetime import datetime, timezone

import aiofiles
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from geoalchemy2.functions import ST_MakePoint, ST_X, ST_Y
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import Incident, IncidentStatus, IncidentType
from app.schemas import IncidentImageSyncResponse, IncidentResponse
from app.websocket import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["incidents"])

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


async def _save_upload_image(image: UploadFile) -> str:
    """Validate extension & size and persist an uploaded incident photo."""
    ext = os.path.splitext(image.filename or "")[1].lower() or ".jpg"
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}",
        )

    content = await image.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded image exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    filename = f"{uuid_lib.uuid4().hex}{ext}"
    filepath = os.path.join(settings.UPLOAD_DIR, filename)
    async with aiofiles.open(filepath, "wb") as f:
        await f.write(content)

    return f"/uploads/{filename}"


@router.post("/incident", response_model=IncidentResponse, status_code=201)
async def create_incident(
    type: IncidentType = Form(...),
    lat: float = Form(..., ge=-90, le=90),
    lng: float = Form(..., ge=-180, le=180),
    description: str = Form(None),
    reported_by: str = Form(None),
    image: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Accept a multipart form with incident data and an optional geo-tagged photo.
    Saves the image locally and broadcasts the new incident to dashboard clients.
    """
    image_url = None
    if image and image.filename:
        image_url = await _save_upload_image(image)

    point = ST_MakePoint(lng, lat)
    now = datetime.now(timezone.utc)

    reporter_id = None
    if reported_by:
        try:
            reporter_id = uuid_lib.UUID(reported_by)
        except ValueError:
            pass

    incident = Incident(
        type=type,
        location=point,
        image_url=image_url,
        description=description,
        reported_by=reporter_id,
        created_at=now,
    )
    db.add(incident)
    await db.flush()

    # `location` was assigned a SQL expression (ST_MakePoint), so it is expired
    # after the flush. Load it eagerly here — the downstream reroute trigger reads
    # it, and an implicit lazy load would raise MissingGreenlet under asyncio.
    await db.refresh(incident, ["location"])

    # Trigger potential reroutes for active fleets
    from app.services.reroute_trigger import trigger_incident_reroute
    await trigger_incident_reroute(incident, db)

    # Dispatch alert
    from app.alert_dispatcher import alert_dispatcher
    severity = "CRITICAL" if type.value in ["landslide", "bridge_collapse"] else "INFORMATIONAL"
    await alert_dispatcher.process_event(
        {
            "event_type": type.value,
            "severity": severity,
            "message": description or f"New {type.value} reported.",
            "source": "field_app",
            "location": {"lat": lat, "lng": lng},
        },
        db=db,
    )

    # Broadcast new incident to dashboard clients
    await manager.broadcast(
        {
            "event": "new_incident",
            "data": {
                "id": str(incident.id),
                "type": type.value,
                "lat": lat,
                "lng": lng,
                "description": description,
                "image_url": image_url,
                "status": "open",
                "created_at": now.isoformat(),
            },
        }
    )

    return IncidentResponse(
        id=incident.id,
        type=type,
        lat=lat,
        lng=lng,
        image_url=image_url,
        description=description,
        status=incident.status,
        reported_by=reporter_id,
        created_at=now,
    )


@router.patch("/incidents/{readable_id}/image", response_model=IncidentImageSyncResponse)
async def sync_incident_image(
    readable_id: str,
    image: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Attach the deferred photo for a satellite-SMS incident (issue #74 §1).

    The SMS bridge plots the hazard immediately with image_url set to the
    "PENDING_NETWORK_SYNC" sentinel; the mobile app calls this once it
    reaches Wi-Fi or 4G and can finally push the high-resolution photo it has
    been holding in its local SQLite queue. Keyed on readable_id — the
    short id from the SMS payload — because that is the only identifier the
    phone has; it never learned the server-side UUID.
    """
    incident = (
        await db.execute(select(Incident).where(Incident.readable_id == readable_id))
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail=f"No incident with id {readable_id}")

    incident.image_url = await _save_upload_image(image)
    await db.commit()

    await manager.broadcast(
        {
            "event": "incident_image_synced",
            "data": {"readable_id": readable_id, "image_url": incident.image_url},
        }
    )

    return IncidentImageSyncResponse(readable_id=readable_id, image_url=incident.image_url)


class IncidentStatusUpdateRequest(BaseModel):
    status: IncidentStatus


@router.get("/incidents", response_model=list[IncidentResponse])
async def list_incidents(
    status: IncidentStatus | None = Query(None, description="Filter by incident status"),
    type: IncidentType | None = Query(None, description="Filter by incident type"),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """List reported incidents with optional status and type filtering."""
    stmt = select(
        Incident.id,
        Incident.type,
        ST_Y(Incident.location).label("lat"),
        ST_X(Incident.location).label("lng"),
        Incident.image_url,
        Incident.description,
        Incident.status,
        Incident.reported_by,
        Incident.created_at,
    )
    if status is not None:
        stmt = stmt.where(Incident.status == status)
    if type is not None:
        stmt = stmt.where(Incident.type == type)
    stmt = stmt.order_by(Incident.created_at.desc()).limit(limit)

    rows = (await db.execute(stmt)).all()
    return [
        IncidentResponse(
            id=row.id,
            type=row.type,
            lat=row.lat,
            lng=row.lng,
            image_url=row.image_url,
            description=row.description,
            status=row.status,
            reported_by=row.reported_by,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.patch("/incidents/{incident_id}/status")
async def update_incident_status(
    incident_id: uuid_lib.UUID,
    payload: IncidentStatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update an incident's resolution status and broadcast the change."""
    incident = await db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    incident.status = payload.status
    await db.commit()

    await manager.broadcast(
        {
            "event": "incident_updated",
            "data": {"id": str(incident.id), "status": payload.status.value},
        }
    )
    return {"id": str(incident.id), "status": payload.status.value}
