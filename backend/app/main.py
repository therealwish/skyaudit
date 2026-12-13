"""FastAPI endpoints for live satellite audits and documented case studies."""

from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.pipeline.benchmark import evaluate_cases
from app.pipeline.mbmp_math import RetrievalError, retrieve_methane_anomaly
from app.pipeline.overlays import render_overlays
from app.pipeline.registry_diff import compare_to_registry, nearby_facilities
from app.pipeline.stac_ingest import SatelliteDataError, load_scene_pair
from app.pipeline.wind_filter import classify_candidates, fetch_wind

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
CACHE_DIR = BACKEND_DIR / "cache"
GROUND_TRUTH_PATH = DATA_DIR / "ground_truth.json"
EPA_FACILITIES_PATH = DATA_DIR / "epa_facilities.csv"
API_VERSION = "phase2-v1"

app = FastAPI(
    title="SkyAudit API",
    description=(
        "Exploratory Sentinel-2 SWIR anomaly audits with wind screening and "
        "transparent evidence metadata. Candidates are not confirmed methane detections."
    ),
    version="0.2.0",
)

default_origins = "http://localhost:3000,http://127.0.0.1:3000"
allowed_origins = [
    origin.strip()
    for origin in os.environ.get("SKYAUDIT_CORS_ORIGINS", default_origins).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _read_ground_truth() -> dict[str, Any]:
    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as file:
        return json.load(file)


def _cache_path(lat: float, lon: float, requested_date: date) -> Path:
    latitude = f"{lat:.6f}".replace("-", "m").replace(".", "p")
    longitude = f"{lon:.6f}".replace("-", "m").replace(".", "p")
    return CACHE_DIR / f"{API_VERSION}_{latitude}_{longitude}_{requested_date.isoformat()}.json"


def _scene_dict(scene: Any) -> dict[str, Any]:
    return {
        "scene_id": scene.scene_id,
        "acquired_at": scene.acquired_at.isoformat(),
        "cloud_cover_percent": scene.cloud_cover,
        "mgrs_tile": scene.mgrs_tile,
        "processing_baseline": scene.processing_baseline,
    }


def _geojson_feature(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": candidate["polygon"],
        "properties": {
            key: value
            for key, value in candidate.items()
            if key not in {"polygon", "origin_lat", "origin_lon", "candidate_id"}
        }
        | {
            "candidate_id": candidate["candidate_id"],
            "origin_lat": candidate["origin_lat"],
            "origin_lon": candidate["origin_lon"],
        },
    }


def _build_audit(lat: float, lon: float, requested_date: date) -> dict[str, Any]:
    scenes = load_scene_pair(lat, lon, requested_date)
    retrieval = retrieve_methane_anomaly(
        scenes.target_b11,
        scenes.target_b12,
        scenes.baseline_b11,
        scenes.baseline_b12,
        scenes.valid_mask,
        scenes.transform,
        scenes.crs,
    )
    wind = fetch_wind(lat, lon, scenes.target.acquired_at)
    classified = classify_candidates(
        retrieval.candidates, wind, scenes.transform, scenes.crs
    )
    verified = [candidate for candidate in classified if candidate["status"] == "VERIFIED_PLUME"]
    rejected = [
        candidate
        for candidate in classified
        if candidate["status"] == "REJECTED_ARTIFACT"
    ]
    registry_results = compare_to_registry(verified, EPA_FACILITIES_PATH)
    overlays = render_overlays(
        retrieval.delta_r,
        scenes.rgb,
        scenes.valid_mask,
        scenes.transform,
        scenes.crs,
    )
    return {
        "query": {
            "lat": lat,
            "lon": lon,
            "requested_date": requested_date.isoformat(),
        },
        "scene": {
            "target": _scene_dict(scenes.target),
            "baseline": _scene_dict(scenes.baseline),
            "valid_pixel_percent": scenes.valid_pixel_percent,
        },
        "wind": {
            "speed_m_s": wind.speed_m_s,
            "direction_from_degrees": wind.direction_from_degrees,
            "downwind_bearing_degrees": wind.downwind_bearing_degrees,
            "observed_at": wind.observed_at.isoformat(),
        },
        "retrieval": {
            "target_normalization": retrieval.target_normalization,
            "baseline_normalization": retrieval.baseline_normalization,
            "candidate_count": len(classified),
        },
        "verified_plumes": registry_results,
        "rejected_artifacts": rejected,
        "candidate_geojson": {
            "type": "FeatureCollection",
            "features": [_geojson_feature(candidate) for candidate in classified],
        },
        "nearby_epa_facilities": nearby_facilities(
            lat, lon, EPA_FACILITIES_PATH
        ),
        "overlays": {
            "delta_r_png": overlays.delta_r_png,
            "rgb_png": overlays.rgb_png,
            "bounds": overlays.bounds,
            "crs": overlays.crs,
        },
        "scientific_limitations": [
            "These are algorithmic SWIR anomaly candidates, not independently confirmed methane detections.",
            "Sentinel-2 SWIR has 20 m pixels and may miss weak or small sources.",
            "Clouds, bright surfaces, surface moisture, flares, acquisition geometry, and wind uncertainty can cause omissions or false positives.",
            "Wind alignment is a screening heuristic and does not prove methane transport or source attribution.",
            "A registry gap means no nearby facility in this EPA GHGRP export; it is not proof of unreported or unregulated emissions.",
        ],
    }


def run_audit(
    lat: float,
    lon: float,
    requested_date: date,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Load a cached audit or run the real-data pipeline and cache its response."""
    path = _cache_path(lat, lon, requested_date)
    if path.is_file() and not force_refresh:
        try:
            with path.open("r", encoding="utf-8") as file:
                cached = json.load(file)
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Could not read audit cache {path}: {error}") from error
        cached["cache_hit"] = True
        cached["cache_key"] = path.name
        return cached

    result = _build_audit(lat, lon, requested_date)
    result["cache_hit"] = False
    result["cache_key"] = path.name
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=CACHE_DIR,
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(result, file, separators=(",", ":"), allow_nan=False)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    return result


@app.get("/api/audit")
def get_audit(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    requested_date: date = Query(..., alias="date"),
    refresh: bool = Query(False),
) -> dict[str, Any]:
    try:
        return run_audit(lat, lon, requested_date, force_refresh=refresh)
    except SatelliteDataError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RetrievalError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/cases")
def get_cases() -> dict[str, Any]:
    cases = _read_ground_truth()["cases"]
    for case in cases:
        case["cache_available"] = _cache_path(
            float(case["lat"]),
            float(case["lon"]),
            date.fromisoformat(case["date"]),
        ).is_file()
    return {
        "cases": cases,
        "count": len(cases),
        "all_cached": all(case["cache_available"] for case in cases),
    }


@app.get("/api/benchmark")
def get_benchmark() -> dict[str, Any]:
    dataset = _read_ground_truth()
    cases = dataset["cases"]
    policy = dataset.get("benchmark_policy", {})

    def audit_case(case: dict[str, Any]) -> dict[str, Any]:
        return run_audit(
            float(case["lat"]),
            float(case["lon"]),
            date.fromisoformat(case["date"]),
        )

    return evaluate_cases(
        cases,
        audit_case,
        match_radius_m=float(policy.get("positive_match_radius_m", 750)),
        reference_date_tolerance_days=int(
            policy.get("reference_date_tolerance_days", 14)
        ),
    )
