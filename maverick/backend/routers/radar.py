"""
radar/radar.py — ADS-B Radar Router
=====================================
Fetches real aircraft data from the public OpenSky Network REST API.
All data is from aircraft that voluntarily broadcast ADS-B publicly —
no private, classified, or non-consenting data is used.

OpenSky Network: https://opensky-network.org (free, anonymous access available)
"""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel

router = APIRouter()

# OpenSky public API — anonymous, rate-limited to ~100 req/day without login
OPENSKY_URL = "https://opensky-network.org/api/states/all"


class Aircraft(BaseModel):
    icao24: str
    callsign: str | None
    origin_country: str | None
    longitude: float | None
    latitude: float | None
    altitude: float | None   # meters
    velocity: float | None   # m/s
    true_track: float | None # heading degrees
    vertical_rate: float | None
    on_ground: bool


def _parse_state(s: list) -> Aircraft | None:
    """Convert raw OpenSky state vector list to Aircraft model."""
    if s[5] is None or s[6] is None:
        return None   # skip aircraft with no position
    return Aircraft(
        icao24=s[0],
        callsign=(s[1] or "").strip() or None,
        origin_country=s[2],
        longitude=s[5],
        latitude=s[6],
        altitude=s[7],
        velocity=s[9],
        true_track=s[10],
        vertical_rate=s[11],
        on_ground=s[8],
    )


@router.get("/aircraft")
async def get_aircraft(
    lat_min: float = Query(default=-90),
    lat_max: float = Query(default=90),
    lon_min: float = Query(default=-180),
    lon_max: float = Query(default=180),
    country: str | None = Query(default=None, description="Filter by origin country"),
    on_ground: bool | None = Query(default=False, description="Include ground traffic"),
):
    """
    Returns all publicly broadcasting ADS-B aircraft in the given bounding box.
    Optionally filter by country of origin.
    """
    params: dict = {}
    if lat_min != -90:  params["lamin"] = lat_min
    if lat_max != 90:   params["lamax"] = lat_max
    if lon_min != -180: params["lomin"] = lon_min
    if lon_max != 180:  params["lomax"] = lon_max

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(OPENSKY_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

    states = data.get("states") or []
    aircraft = []
    for s in states:
        a = _parse_state(s)
        if a is None:
            continue
        if on_ground is False and a.on_ground:
            continue
        if country and (a.origin_country or "").lower() != country.lower():
            continue
        aircraft.append(a.dict())

    return {"count": len(aircraft), "aircraft": aircraft, "time": data.get("time")}


@router.get("/aircraft/{icao24}")
async def get_aircraft_detail(icao24: str):
    """
    Returns details for a single aircraft by ICAO24 hex code.
    Uses OpenSky metadata endpoint for richer info (type, registration, operator).
    """
    async with httpx.AsyncClient(timeout=10) as client:
        # Live position
        resp = await client.get(OPENSKY_URL, params={"icao24": icao24})
        resp.raise_for_status()
        data = resp.json()
        states = data.get("states") or []
        position = _parse_state(states[0]).dict() if states else {}

        # Metadata (aircraft database)
        meta_url = f"https://opensky-network.org/api/metadata/aircraft/icao/{icao24}"
        try:
            meta_resp = await client.get(meta_url)
            meta = meta_resp.json() if meta_resp.status_code == 200 else {}
        except Exception:
            meta = {}

    return {
        "icao24": icao24,
        "position": position,
        "registration": meta.get("registration"),
        "aircraft_type": meta.get("typecode"),
        "manufacturer": meta.get("manufacturericao"),
        "model": meta.get("model"),
        "operator": meta.get("operatorcallsign"),
        "owner": meta.get("owner"),
        "country": meta.get("country"),
    }
