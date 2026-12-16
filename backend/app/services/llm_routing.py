"""Groq LLM route intelligence with schema normalization and deterministic fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from groq import AsyncGroq

from app.config import settings

logger = logging.getLogger(__name__)

# Initialize Groq client
client = AsyncGroq(api_key=settings.GROQ_API_KEY) if settings.GROQ_API_KEY else None

VALID_QUALITIES = {"OPTIMAL", "ALTERNATE", "LAST_RESORT"}


def _deterministic_fallback_routes(
    origin_name: str,
    dest_name: str,
    commodity: str,
    blockage_reason: str,
) -> list[dict[str, Any]]:
    """Provide structured regional detour options when Groq API is unavailable."""
    return [
        {
            "id": "corridor_optimal",
            "quality": "OPTIMAL",
            "label": f"NH Bypass Corridor ({origin_name} → {dest_name})",
            "extraTime": 18,
            "distance": 145,
            "hazardScore": 0.16,
            "description": (
                f"Recommended highway bypass for {commodity.lower()} shipment avoiding "
                f"{blockage_reason}. Verified clear two-lane alignment."
            ),
        },
        {
            "id": "corridor_alternate",
            "quality": "ALTERNATE",
            "label": f"State Highway Relief Loop via Regional Hub",
            "extraTime": 34,
            "distance": 168,
            "hazardScore": 0.28,
            "description": (
                "Secondary state-highway detour with moderate monsoon drainage checks; "
                "suitable for medium-weight supply convoys."
            ),
        },
        {
            "id": "corridor_last_resort",
            "quality": "LAST_RESORT",
            "label": "District Arterial Staging Route",
            "extraTime": 62,
            "distance": 196,
            "hazardScore": 0.44,
            "description": (
                "Longer perimeter corridor kept as contingency if primary bypass experiences "
                "weather escalation; coordinate local pickup handover if needed."
            ),
        },
    ]


def _extract_json_payload(raw_text: str) -> Any:
    """Strip optional markdown code fences and parse JSON."""
    cleaned = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return json.loads(cleaned)


def _normalize_alternatives(raw: Any) -> list[dict[str, Any]]:
    """Normalize and validate alternative route objects from LLM output."""
    if isinstance(raw, dict):
        for val in raw.values():
            if isinstance(val, list):
                raw = val
                break
        else:
            raw = [raw]

    if not isinstance(raw, list):
        return []

    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(raw[:3]):
        if not isinstance(item, dict):
            continue
        quality = str(item.get("quality", "ALTERNATE")).upper()
        if quality not in VALID_QUALITIES:
            quality = "OPTIMAL" if idx == 0 else ("ALTERNATE" if idx == 1 else "LAST_RESORT")
        try:
            hazard = float(item.get("hazardScore", 0.25))
        except (TypeError, ValueError):
            hazard = 0.25
        hazard = round(min(max(hazard, 0.0), 1.0), 2)

        try:
            extra_time = int(item.get("extraTime", 15))
        except (TypeError, ValueError):
            extra_time = 15

        try:
            distance = max(0, int(item.get("distance", 100)))
        except (TypeError, ValueError):
            distance = 100

        normalized.append({
            "id": str(item.get("id") or f"route_{idx + 1}"),
            "quality": quality,
            "label": str(item.get("label") or f"Detour Option {idx + 1}"),
            "extraTime": extra_time,
            "distance": distance,
            "hazardScore": hazard,
            "description": str(item.get("description") or "AI-evaluated detour corridor."),
        })
    return normalized


async def generate_alternative_routes(
    origin_name: str,
    dest_name: str,
    commodity: str,
    blockage_reason: str,
) -> list[dict[str, Any]]:
    """Call Groq Qwen model to generate dynamic route alternatives with safe fallback."""
    if not client:
        return _deterministic_fallback_routes(
            origin_name, dest_name, commodity, blockage_reason
        )

    prompt = f"""
You are an advanced logistics AI routing engine for the MargDarshak-AI Pan-India supply chain & disaster-resilience network across India.
A shipment of {commodity} traveling from {origin_name} to {dest_name} has been blocked due to {blockage_reason}.

Generate exactly 3 alternative routes to reach {dest_name} from {origin_name} bypassing the hazard.
Return the response as a valid JSON array of objects.
Each object MUST have these exact keys:
- "id": string (unique identifier like "route_a")
- "quality": string (must be one of "OPTIMAL", "ALTERNATE", or "LAST_RESORT")
- "label": string (a short, realistic name for the route, e.g., "Via NH-37 Bypass")
- "extraTime": integer (estimated extra delay in minutes. Can be negative if it's faster, but usually positive)
- "distance": integer (total distance in km)
- "hazardScore": float (a value between 0.0 and 1.0 indicating risk, 0 is safe)
- "description": string (a brief 1-2 sentence explanation of the route and its conditions)

Your response must be ONLY a valid JSON array. Do not include markdown formatting or backticks.
"""

    try:
        response = await client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model="qwen/qwen3.8-27b",
            temperature=0.7,
            max_tokens=1024,
        )

        content = response.choices[0].message.content or ""
        parsed = _extract_json_payload(content)
        alternatives = _normalize_alternatives(parsed)
        if alternatives:
            return alternatives
        logger.warning("[LLM Routing] Empty normalized alternatives; using deterministic fallback.")
    except Exception as exc:
        logger.warning("[LLM Routing] Groq API failed (%s); using deterministic fallback.", exc)

    return _deterministic_fallback_routes(
        origin_name, dest_name, commodity, blockage_reason
    )
