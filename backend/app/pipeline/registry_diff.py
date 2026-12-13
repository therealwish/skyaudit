"""Geodesic matching of plume origins to the local EPA GHGRP facility export."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import duckdb
from pyproj import Geod

from app.config import EPA_MATCH_RADIUS_METERS


REQUIRED_COLUMNS = {
    "facility_id",
    "name",
    "operator",
    "lat",
    "lon",
    "emissions_mt_co2e",
}
GEOD = Geod(ellps="WGS84")


class RegistryDataError(RuntimeError):
    """Raised when the EPA registry export is missing or malformed."""


def _load_facilities(csv_path: Path) -> list[tuple[Any, ...]]:
    if not csv_path.is_file():
        raise RegistryDataError(f"EPA facility file does not exist: {csv_path}")
    with csv_path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise RegistryDataError("EPA facility CSV has no header row.")
        missing = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing:
            raise RegistryDataError(
                "EPA facility CSV is missing required columns: "
                + ", ".join(sorted(missing))
            )
        facilities = []
        for line, row in enumerate(reader, start=2):
            try:
                lat, lon = float(row["lat"]), float(row["lon"])
                if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                    raise ValueError("coordinates out of bounds")
                emissions = (
                    float(row["emissions_mt_co2e"])
                    if row["emissions_mt_co2e"]
                    else None
                )
                facilities.append(
                    (
                        row["facility_id"],
                        row["name"],
                        row["operator"],
                        lat,
                        lon,
                        emissions,
                    )
                )
            except (TypeError, ValueError) as error:
                raise RegistryDataError(
                    f"Invalid facility row {line}: {error}"
                ) from error
    return facilities


def compare_to_registry(
    plume_origins: list[dict[str, Any]],
    csv_path: str | Path,
    radius_meters: float = EPA_MATCH_RADIUS_METERS,
) -> list[dict[str, Any]]:
    """Return nearest facility and transparent Haversine distance per origin."""
    facilities = _load_facilities(Path(csv_path))
    connection = duckdb.connect(":memory:")
    try:
        connection.execute(
            """
            CREATE TABLE facilities (
                facility_id VARCHAR, name VARCHAR, operator VARCHAR,
                lat DOUBLE, lon DOUBLE, emissions_mt_co2e DOUBLE
            )
            """
        )
        connection.executemany(
            "INSERT INTO facilities VALUES (?, ?, ?, ?, ?, ?)", facilities
        )
        results = []
        for plume in plume_origins:
            rows = connection.execute(
                """
                SELECT facility_id, name, operator, emissions_mt_co2e,
                       2.0 * 6371008.8 * asin(sqrt(least(1.0,
                           sin(radians((lat - ?) / 2.0)) ^ 2
                           + cos(radians(?)) * cos(radians(lat))
                           * sin(radians((lon - ?) / 2.0)) ^ 2
                       ))) AS distance_m
                FROM facilities
                ORDER BY distance_m
                LIMIT 1
                """,
                [float(plume["origin_lat"]), float(plume["origin_lat"]), float(plume["origin_lon"])],
            ).fetchone()
            nearest = None
            if rows:
                nearest = {
                    "facility_id": rows[0],
                    "name": rows[1],
                    "operator": rows[2],
                    "emissions_mt_co2e": rows[3],
                    "distance_m": float(rows[4]),
                }
            results.append(
                {
                    **plume,
                    "registry_status": (
                        "REPORTED_FACILITY"
                        if nearest and nearest["distance_m"] <= radius_meters
                        else "UNREPORTED_GAP"
                    ),
                    "nearest_facility": nearest,
                    "audit_radius_m": radius_meters,
                }
            )
        return results
    finally:
        connection.close()


def nearby_facilities(
    lat: float,
    lon: float,
    csv_path: str | Path,
    radius_meters: float = 5_000.0,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return real EPA registry facilities within a geodesic radius."""
    nearby = []
    for facility_id, name, operator, fac_lat, fac_lon, emissions in _load_facilities(
        Path(csv_path)
    ):
        _, _, distance = GEOD.inv(lon, lat, fac_lon, fac_lat)
        if distance <= radius_meters:
            nearby.append(
                {
                    "facility_id": facility_id,
                    "name": name,
                    "operator": operator,
                    "lat": fac_lat,
                    "lon": fac_lon,
                    "emissions_mt_co2e": emissions,
                    "distance_m": float(distance),
                }
            )
    nearby.sort(key=lambda facility: facility["distance_m"])
    return nearby[:limit]
