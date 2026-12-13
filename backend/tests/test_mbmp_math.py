import numpy as np
from affine import Affine

from app.pipeline.mbmp_math import retrieve_methane_anomaly


def _scene_with_anomaly():
    rng = np.random.default_rng(42)
    shape = (64, 64)
    noise = rng.normal(0, 0.0002, size=shape).astype(np.float32)
    baseline_b11 = 0.24 + noise
    baseline_b12 = 0.24 + noise
    target_b11 = 0.24 + noise
    target_b12 = 0.24 + noise
    target_b12[25:36, 27:39] -= 0.045
    return target_b11, target_b12, baseline_b11, baseline_b12


def test_retrieval_recovers_negative_spectral_anomaly_and_candidate():
    arrays = _scene_with_anomaly()
    result = retrieve_methane_anomaly(
        *arrays,
        valid_mask=np.ones(arrays[0].shape, dtype=bool),
        transform=Affine(20, 0, 500_000, 0, -20, 3_600_000),
        crs="EPSG:32613",
    )

    assert result.target_normalization > 0
    assert result.baseline_normalization > 0
    assert np.nanmean(result.delta_r[25:36, 27:39]) < -0.05
    assert result.candidates
    candidate = result.candidates[0]
    assert candidate.area_m2 >= 3_200
    assert candidate.peak_delta_r < candidate.mean_delta_r < 0
    assert candidate.polygon["type"] in ("Polygon", "MultiPolygon")


def test_invalid_pixels_are_excluded_from_normalization_and_segmentation():
    arrays = _scene_with_anomaly()
    valid = np.ones(arrays[0].shape, dtype=bool)
    valid[:20, :] = False
    result = retrieve_methane_anomaly(
        *arrays,
        valid_mask=valid,
        transform=Affine(20, 0, 500_000, 0, -20, 3_600_000),
        crs="EPSG:32613",
    )

    assert np.isnan(result.delta_r[:20, :]).all()
    assert np.isnan(result.robust_z[:20, :]).all()


def test_mismatched_array_shapes_are_rejected():
    arrays = _scene_with_anomaly()
    try:
        retrieve_methane_anomaly(
            arrays[0][:-1],
            arrays[1],
            arrays[2],
            arrays[3],
            np.ones(arrays[0].shape, dtype=bool),
            Affine.identity(),
            "EPSG:32613",
        )
    except ValueError as error:
        assert "equal shape" in str(error)
    else:
        raise AssertionError("Mismatched arrays should be rejected.")
