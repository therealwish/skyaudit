"""Exploratory site-level comparison against documented plume and control cases."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from pyproj import Geod

geod = Geod(ellps="WGS84")


def _distance_m(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    _, _, distance = geod.inv(lon_a, lat_a, lon_b, lat_b)
    return float(distance)


def _detections_within_radius(
    audit: dict[str, Any], lat: float, lon: float, radius_m: float
) -> tuple[bool, float | None]:
    candidates = audit.get("verified_plumes", [])
    distances = [
        _distance_m(lat, lon, float(item["origin_lat"]), float(item["origin_lon"]))
        for item in candidates
    ]
    nearest = min(distances) if distances else None
    return nearest is not None and nearest <= radius_m, nearest


def evaluate_cases(
    cases: list[dict[str, Any]],
    audit_for_case: Callable[[dict[str, Any]], dict[str, Any]],
    match_radius_m: float = 750.0,
    reference_date_tolerance_days: int = 14,
) -> dict[str, Any]:
    """Compute real confusion counts; controls remain explicitly provisional."""
    counts = {"TP": 0, "FP": 0, "TN": 0, "FN": 0}
    sites = []
    for case in cases:
        audit = audit_for_case(case)
        predicted, nearest_distance = _detections_within_radius(
            audit,
            float(case["lat"]),
            float(case["lon"]),
            match_radius_m,
        )
        observed_positive = case["label"] == "positive"
        scene = audit.get("scene", {}).get("target", {})
        event_date = case.get("observation", {}).get("date")
        scene_date = scene.get("acquired_at", "")
        temporal_offset_days = None
        if scene_date and event_date:
            temporal_offset_days = abs(
                (date.fromisoformat(scene_date[:10]) - date.fromisoformat(event_date)).days
            )
        temporally_evaluable = (
            not observed_positive
            or temporal_offset_days is None
            or temporal_offset_days <= reference_date_tolerance_days
        )
        if not temporally_evaluable:
            sites.append(
                {
                    "case_id": case["case_id"],
                    "site": case["site"],
                    "label": case["label"],
                    "outcome": "NOT_EVALUABLE",
                    "predicted_positive": predicted,
                    "nearest_detection_distance_m": nearest_distance,
                    "match_radius_m": match_radius_m,
                    "reference_date": event_date,
                    "sentinel_acquired_at": scene_date or None,
                    "temporal_offset_days": temporal_offset_days,
                    "reference": case.get("reference"),
                    "audit_cache_key": audit.get("cache_key"),
                }
            )
            continue
        outcome = (
            "TP"
            if observed_positive and predicted
            else "FN"
            if observed_positive
            else "FP"
            if predicted
            else "TN"
        )
        counts[outcome] += 1
        sites.append(
            {
                "case_id": case["case_id"],
                "site": case["site"],
                "label": case["label"],
                "outcome": outcome,
                "predicted_positive": predicted,
                "nearest_detection_distance_m": nearest_distance,
                "match_radius_m": match_radius_m,
                "temporally_evaluable": True,
                "reference_date": event_date,
                "sentinel_acquired_at": scene_date or None,
                "temporal_offset_days": temporal_offset_days,
                "reference": case.get("reference"),
                "audit_cache_key": audit.get("cache_key"),
            }
        )

    precision_denominator = counts["TP"] + counts["FP"]
    recall_denominator = counts["TP"] + counts["FN"]
    precision = counts["TP"] / precision_denominator if precision_denominator else None
    recall = counts["TP"] / recall_denominator if recall_denominator else None
    return {
        "benchmark_type": "exploratory_site_level_screen",
        "is_scientifically_validated": False,
        "interpretation": (
            "Counts are computed from real Sentinel-2 audits. Positive labels are "
            "independent Carbon Mapper plume observations; negative labels are "
            "land-use control sites, not independently verified methane-free "
            "observations. Reference and Sentinel dates may differ; treat these "
            "metrics as exploratory, not operational precision or recall."
        ),
        "reference_sources": [
            "Carbon Mapper STAC methane plume observations (non-commercial, attribution and share-alike terms)",
            "EIA-860 solar generator records and OpenStreetMap control features",
        ],
        "matching": {
            "method": "nearest wind-screened candidate origin to the reference/control point",
            "radius_m": match_radius_m,
            "maximum_positive_reference_date_offset_days": reference_date_tolerance_days,
        },
        "counts": counts,
        "total_cases": len(sites),
        "evaluated_cases": sum(counts.values()),
        "not_evaluable_cases": sum(site["outcome"] == "NOT_EVALUABLE" for site in sites),
        "precision": precision,
        "recall": recall,
        "sites": sites,
    }
