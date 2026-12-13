"""Run the Phase 1 pipeline against real Sentinel-2, ERA5, and EPA data."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.pipeline.mbmp_math import retrieve_methane_anomaly
from app.pipeline.registry_diff import compare_to_registry
from app.pipeline.stac_ingest import load_scene_pair
from app.pipeline.wind_filter import classify_candidates, fetch_wind


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lat", required=True, type=float)
    parser.add_argument("--lon", required=True, type=float)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument(
        "--epa-csv",
        type=Path,
        default=BACKEND / "data" / "epa_facilities.csv",
    )
    args = parser.parse_args()
    try:
        scenes = load_scene_pair(args.lat, args.lon, args.date)
        retrieval = retrieve_methane_anomaly(
            scenes.target_b11,
            scenes.target_b12,
            scenes.baseline_b11,
            scenes.baseline_b12,
            scenes.valid_mask,
            scenes.transform,
            scenes.crs,
        )
        wind = fetch_wind(args.lat, args.lon, scenes.target.acquired_at)
        candidates = classify_candidates(
            retrieval.candidates, wind, scenes.transform, scenes.crs
        )
        registry = compare_to_registry(candidates, args.epa_csv)
    except Exception as error:
        print(f"Live audit failed: {error}", file=sys.stderr)
        return 1

    result = {
        "target_scene": scenes.target.__dict__,
        "baseline_scene": scenes.baseline.__dict__,
        "valid_pixel_percent": scenes.valid_pixel_percent,
        "target_normalization": retrieval.target_normalization,
        "baseline_normalization": retrieval.baseline_normalization,
        "wind": {
            "speed_m_s": wind.speed_m_s,
            "direction_from_degrees": wind.direction_from_degrees,
            "observed_at": wind.observed_at.isoformat(),
        },
        "candidate_count": len(registry),
        "candidates": registry,
        "scientific_limitations": [
            "Candidates are algorithmic anomalies, not independently confirmed methane detections.",
            "Sentinel-2 SWIR has 20 m pixels and is insensitive to small or weak emitters.",
            "Clouds, bright surfaces, surface moisture, viewing geometry, and wind uncertainty can cause omissions or false positives.",
            "Wind alignment is a screening heuristic; it does not prove methane transport or source attribution.",
            "GHGRP coverage is thresholded reporting, so absence from this registry is not evidence that a source is unregulated.",
        ],
    }
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
