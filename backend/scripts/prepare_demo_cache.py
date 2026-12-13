"""Run real audits and cache each curated case for fast demo loading."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.main import GROUND_TRUTH_PATH, run_audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-run audits even when a cache file already exists.",
    )
    args = parser.parse_args()
    with GROUND_TRUTH_PATH.open("r", encoding="utf-8") as file:
        cases = json.load(file)["cases"]
    for index, case in enumerate(cases, start=1):
        result = run_audit(
            float(case["lat"]),
            float(case["lon"]),
            date.fromisoformat(case["date"]),
            force_refresh=args.refresh,
        )
        print(
            f"[{index}/{len(cases)}] {case['case_id']}: "
            f"{result['scene']['target']['scene_id']}, "
            f"{result['retrieval']['candidate_count']} candidates, "
            f"cache={'hit' if result['cache_hit'] else 'written'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
