"""ERA5 wind retrieval, axial plume alignment, and upwind-origin estimation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
from typing import Any

import httpx
import numpy as np
from pyproj import CRS, Transformer

from app.config import (
    MAX_WIND_DEVIATION_DEGREES,
    MIN_AXIS_RATIO,
    MIN_ECCENTRICITY,
    MIN_WIND_SPEED_M_S,
)
from app.pipeline.mbmp_math import Candidate

WIND_API = "https://archive-api.open-meteo.com/v1/archive"


@dataclass(frozen=True)
class WindObservation:
    speed_m_s: float
    direction_from_degrees: float
    observed_at: datetime

    @property
    def downwind_bearing_degrees(self) -> float:
        return downwind_bearing(self.direction_from_degrees)


def downwind_bearing(meteorological_from_degrees: float) -> float:
    return (meteorological_from_degrees + 180.0) % 360.0


def plume_axis_bearing(orientation_radians: float) -> float:
    return (-math.degrees(orientation_radians)) % 180.0


def axial_deviation(plume_bearing: float, downwind_bearing: float) -> float:
    difference = abs(plume_bearing - (downwind_bearing % 180.0))
    return min(difference, 180.0 - difference)


def wind_alignment_score(deviation_degrees: float) -> float:
    return max(0.0, 1.0 - deviation_degrees / 90.0)


def fetch_wind(
    lat: float,
    lon: float,
    acquisition: datetime,
    client: httpx.Client | None = None,
) -> WindObservation:
    """Fetch same-date ERA5 hourly winds and choose the nearest UTC hour."""
    owns_client = client is None
    client = client or httpx.Client(timeout=30.0)
    try:
        response = client.get(
            WIND_API,
            params={
                "latitude": lat,
                "longitude": lon,
                "start_date": acquisition.date().isoformat(),
                "end_date": acquisition.date().isoformat(),
                "hourly": "wind_speed_10m,wind_direction_10m",
                "wind_speed_unit": "ms",
                "timezone": "UTC",
            },
        )
        response.raise_for_status()
        payload = response.json()
    finally:
        if owns_client:
            client.close()

    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    speeds = hourly.get("wind_speed_10m", [])
    directions = hourly.get("wind_direction_10m", [])
    if not times or len(times) != len(speeds) or len(times) != len(directions):
        raise RuntimeError("Open-Meteo returned incomplete hourly wind data.")
    timestamps = [
        datetime.fromisoformat(value.replace("Z", "+00:00")).replace(
            tzinfo=timezone.utc
        )
        for value in times
    ]
    acquisition_utc = acquisition.astimezone(timezone.utc)
    index = min(range(len(timestamps)), key=lambda idx: abs(timestamps[idx] - acquisition_utc))
    speed, direction = speeds[index], directions[index]
    if speed is None or direction is None:
        raise RuntimeError(
            f"Open-Meteo has no wind observation for {timestamps[index].isoformat()}."
        )
    return WindObservation(float(speed), float(direction), timestamps[index])


def _upwind_origin(
    candidate: Candidate,
    wind: WindObservation,
    transform: Any,
    crs: Any,
) -> tuple[float, float]:
    angle = math.radians(wind.downwind_bearing_degrees)
    downwind = np.array([math.sin(angle), math.cos(angle)])
    rows, cols = candidate.pixel_coords[:, 0], candidate.pixel_coords[:, 1]
    xs = transform.c + (cols + 0.5) * transform.a + (rows + 0.5) * transform.b
    ys = transform.f + (cols + 0.5) * transform.d + (rows + 0.5) * transform.e
    to_wgs84 = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    center_lon, center_lat = to_wgs84.transform(
        float(np.mean(xs)), float(np.mean(ys))
    )
    zone = min(60, max(1, int((center_lon + 180) // 6) + 1))
    utm_epsg = (32600 if center_lat >= 0 else 32700) + zone
    utm_crs = CRS.from_epsg(utm_epsg)
    to_meters = Transformer.from_crs(crs, utm_crs, always_xy=True)
    x_m, y_m = to_meters.transform(xs, ys)
    projections = x_m * downwind[0] + y_m * downwind[1]
    cutoff = np.percentile(projections, 10)
    selected = projections <= cutoff
    origin_x = float(np.mean(np.asarray(x_m)[selected]))
    origin_y = float(np.mean(np.asarray(y_m)[selected]))
    to_wgs84 = Transformer.from_crs(utm_crs, "EPSG:4326", always_xy=True)
    origin_lon, origin_lat = to_wgs84.transform(origin_x, origin_y)
    return float(origin_lat), float(origin_lon)


def classify_candidates(
    candidates: list[Candidate],
    wind: WindObservation,
    transform: Any,
    crs: Any,
) -> list[dict[str, Any]]:
    results = []
    downwind = wind.downwind_bearing_degrees
    for candidate in candidates:
        plume_bearing = plume_axis_bearing(candidate.orientation_radians)
        deviation = axial_deviation(plume_bearing, downwind)
        elongation_ratio = (
            candidate.major_axis_pixels / candidate.minor_axis_pixels
            if candidate.minor_axis_pixels > 0
            else math.inf
        )
        elongated = (
            candidate.eccentricity >= MIN_ECCENTRICITY
            or elongation_ratio >= MIN_AXIS_RATIO
        )
        if not elongated:
            status, rejection = "REJECTED_ARTIFACT", "low_elongation"
        elif wind.speed_m_s < MIN_WIND_SPEED_M_S:
            status, rejection = "REJECTED_ARTIFACT", "stagnant_wind"
        elif deviation > MAX_WIND_DEVIATION_DEGREES:
            status, rejection = "REJECTED_ARTIFACT", "wind_misaligned"
        else:
            status, rejection = "VERIFIED_PLUME", None
        origin = _upwind_origin(candidate, wind, transform, crs)
        results.append(
            {
                "candidate_id": candidate.candidate_id,
                "status": status,
                "rejection_reason": rejection,
                "wind_alignment_score": wind_alignment_score(deviation),
                "wind_deviation_degrees": deviation,
                "plume_axis_bearing_degrees": plume_bearing,
                "downwind_bearing_degrees": downwind,
                "wind_speed_m_s": wind.speed_m_s,
                "origin_lat": origin[0],
                "origin_lon": origin[1],
                "polygon": candidate.polygon,
                "area_m2": candidate.area_m2,
                "peak_delta_r": candidate.peak_delta_r,
                "mean_delta_r": candidate.mean_delta_r,
            }
        )
    return results
