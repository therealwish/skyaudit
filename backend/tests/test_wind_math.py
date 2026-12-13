import math
from datetime import datetime, timezone

import numpy as np
import pytest
from affine import Affine

from app.pipeline.mbmp_math import Candidate
from app.pipeline.wind_filter import (
    WindObservation,
    axial_deviation,
    classify_candidates,
    downwind_bearing,
    plume_axis_bearing,
    wind_alignment_score,
)


@pytest.mark.parametrize(
    ("wind_from", "expected_downwind"),
    [(0, 180), (90, 270), (180, 0), (270, 90), (350, 170)],
)
def test_downwind_bearing_is_opposite_meteorological_from(wind_from, expected_downwind):
    assert downwind_bearing(wind_from) == expected_downwind


@pytest.mark.parametrize(
    ("orientation", "expected_axis"),
    [(0, 0), (math.pi / 4, 135), (-math.pi / 4, 45), (math.pi / 2, 90)],
)
def test_regionprops_orientation_maps_to_undirected_compass_axis(
    orientation, expected_axis
):
    assert plume_axis_bearing(orientation) == pytest.approx(expected_axis)


@pytest.mark.parametrize(
    ("plume", "downwind", "expected"),
    [(10, 190, 0), (5, 95, 90), (175, 5, 10), (40, 25, 15)],
)
def test_axial_deviation_wraps_at_180_degrees(plume, downwind, expected):
    assert axial_deviation(plume, downwind) == pytest.approx(expected)


def test_alignment_score_is_bounded_and_decreases_with_deviation():
    assert wind_alignment_score(0) == 1
    assert wind_alignment_score(45) == 0.5
    assert wind_alignment_score(90) == 0
    assert wind_alignment_score(120) == 0


@pytest.mark.parametrize(
    ("eccentricity", "major", "minor", "wind_speed", "wind_from", "status", "reason"),
    [
        (0.2, 10, 9, 3.0, 180, "REJECTED_ARTIFACT", "low_elongation"),
        (0.8, 20, 10, 0.5, 180, "REJECTED_ARTIFACT", "stagnant_wind"),
        (0.8, 20, 10, 3.0, 270, "REJECTED_ARTIFACT", "wind_misaligned"),
        (0.8, 20, 10, 3.0, 180, "VERIFIED_PLUME", None),
    ],
)
def test_candidate_classification_keeps_rejected_artifacts_with_reasons(
    eccentricity, major, minor, wind_speed, wind_from, status, reason
):
    candidate = Candidate(
        candidate_id=1,
        polygon={"type": "Polygon", "coordinates": []},
        area_m2=3200,
        centroid_row=5,
        centroid_col=5,
        eccentricity=eccentricity,
        orientation_radians=0,
        major_axis_pixels=major,
        minor_axis_pixels=minor,
        peak_delta_r=-0.1,
        mean_delta_r=-0.07,
        pixel_coords=np.array([[5, 5], [5, 6], [6, 5], [6, 6]]),
    )
    wind = WindObservation(
        speed_m_s=wind_speed,
        direction_from_degrees=wind_from,
        observed_at=datetime(2023, 6, 1, tzinfo=timezone.utc),
    )
    result = classify_candidates(
        [candidate],
        wind,
        Affine(20, 0, 500_000, 0, -20, 3_600_000),
        "EPSG:32613",
    )[0]

    assert result["status"] == status
    assert result["rejection_reason"] == reason
