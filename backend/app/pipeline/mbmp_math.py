"""Multi-band, multi-pass SWIR anomaly retrieval and candidate extraction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from pyproj import Transformer
from rasterio.features import shapes
from skimage.measure import label, regionprops
from skimage.morphology import opening
from shapely.geometry import shape
from shapely import transform as transform_geometry

from app.config import (
    METHANE_DELTA_R_FLOOR,
    METHANE_Z_THRESHOLD,
    MIN_CLUSTER_PIXELS,
)


class RetrievalError(RuntimeError):
    """Raised when reflectance inputs cannot produce a stable retrieval."""


@dataclass
class Candidate:
    candidate_id: int
    polygon: dict[str, Any]
    area_m2: float
    centroid_row: float
    centroid_col: float
    eccentricity: float
    orientation_radians: float
    major_axis_pixels: float
    minor_axis_pixels: float
    peak_delta_r: float
    mean_delta_r: float
    pixel_coords: np.ndarray


@dataclass
class RetrievalResult:
    delta_r: np.ndarray
    robust_z: np.ndarray
    target_normalization: float
    baseline_normalization: float
    candidates: list[Candidate]


def _normalization(b11: np.ndarray, b12: np.ndarray, valid: np.ndarray) -> float:
    denominator = float(np.sum(np.square(b12[valid]), dtype=np.float64))
    if not np.isfinite(denominator) or denominator <= 0:
        raise RetrievalError("Band 12 has no positive, finite energy in valid pixels.")
    factor = float(
        np.sum(b11[valid] * b12[valid], dtype=np.float64) / denominator
    )
    if not np.isfinite(factor) or factor <= 0:
        raise RetrievalError("Could not calculate a positive scene normalization factor.")
    return factor


def _geojson_polygon(
    component: np.ndarray, transform: Any, source_crs: Any
) -> dict[str, Any]:
    geometries = [
        shape(geometry)
        for geometry, value in shapes(
            component.astype(np.uint8),
            mask=component,
            transform=transform,
            connectivity=8,
        )
        if value == 1
    ]
    if not geometries:
        raise RetrievalError("Could not polygonize a segmented candidate.")
    merged = geometries[0]
    for geometry in geometries[1:]:
        merged = merged.union(geometry)
    transformer = Transformer.from_crs(source_crs, "EPSG:4326", always_xy=True)
    geographic = transform_geometry(
        merged, transformer.transform, interleaved=False
    )
    return geographic.__geo_interface__


def retrieve_methane_anomaly(
    target_b11: np.ndarray,
    target_b12: np.ndarray,
    baseline_b11: np.ndarray,
    baseline_b12: np.ndarray,
    valid_mask: np.ndarray,
    transform: Any,
    crs: Any,
    pixel_size_m: float = 20.0,
) -> RetrievalResult:
    arrays = (target_b11, target_b12, baseline_b11, baseline_b12)
    if any(array.shape != valid_mask.shape for array in arrays):
        raise ValueError("All reflectance arrays and the validity mask must have equal shape.")
    valid = (
        valid_mask.astype(bool)
        & np.logical_and.reduce([np.isfinite(array) & (array > 0) for array in arrays])
    )
    if not np.any(valid):
        raise RetrievalError("No valid reflectance pixels remain after masking.")

    target_c = _normalization(target_b11, target_b12, valid)
    baseline_c = _normalization(baseline_b11, baseline_b12, valid)
    target_r = np.full(valid.shape, np.nan, dtype=np.float32)
    baseline_r = np.full(valid.shape, np.nan, dtype=np.float32)
    target_r[valid] = (
        target_c * target_b12[valid] - target_b11[valid]
    ) / target_b11[valid]
    baseline_r[valid] = (
        baseline_c * baseline_b12[valid] - baseline_b11[valid]
    ) / baseline_b11[valid]
    delta_r = np.full(valid.shape, np.nan, dtype=np.float32)
    delta_r[valid] = target_r[valid] - baseline_r[valid]

    values = delta_r[valid]
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    robust_z = np.full(valid.shape, np.nan, dtype=np.float32)
    if mad > 0 and np.isfinite(mad):
        robust_z[valid] = (values - median) / (1.4826 * mad)
        candidate_mask = (
            valid
            & (robust_z < METHANE_Z_THRESHOLD)
            & (delta_r < METHANE_DELTA_R_FLOOR)
        )
    else:
        candidate_mask = np.zeros(valid.shape, dtype=bool)

    cross = np.array([[False, True, False], [True, True, True], [False, True, False]])
    opened = opening(candidate_mask, footprint=cross)
    labels = label(opened, connectivity=2)
    candidates: list[Candidate] = []
    for region in regionprops(labels, intensity_image=np.nan_to_num(delta_r, nan=0.0)):
        if region.area < MIN_CLUSTER_PIXELS:
            continue
        region_mask = labels == region.label
        candidates.append(
            Candidate(
                candidate_id=len(candidates) + 1,
                polygon=_geojson_polygon(region_mask, transform, crs),
                area_m2=float(region.area * pixel_size_m**2),
                centroid_row=float(region.centroid[0]),
                centroid_col=float(region.centroid[1]),
                eccentricity=float(region.eccentricity),
                orientation_radians=float(region.orientation),
                major_axis_pixels=float(region.axis_major_length),
                minor_axis_pixels=float(region.axis_minor_length),
                peak_delta_r=float(np.min(delta_r[region_mask])),
                mean_delta_r=float(np.mean(delta_r[region_mask])),
                pixel_coords=region.coords.copy(),
            )
        )
    return RetrievalResult(
        delta_r=delta_r,
        robust_z=robust_z,
        target_normalization=target_c,
        baseline_normalization=baseline_c,
        candidates=candidates,
    )
