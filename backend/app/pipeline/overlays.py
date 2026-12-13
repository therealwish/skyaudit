"""Reproject satellite evidence to PNG images aligned for a MapLibre image source."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import numpy as np
from PIL import Image
from rasterio.transform import array_bounds
from rasterio.warp import Resampling, calculate_default_transform, reproject

from app.config import METHANE_DELTA_R_FLOOR


@dataclass(frozen=True)
class OverlayResult:
    delta_r_png: str
    rgb_png: str
    bounds: list[list[float]]
    crs: str


_PLASMA_STOPS = np.array(
    [
        [13, 8, 135],
        [75, 3, 161],
        [125, 3, 168],
        [168, 34, 150],
        [203, 70, 121],
        [229, 107, 93],
        [248, 148, 65],
        [253, 195, 40],
        [240, 249, 33],
    ],
    dtype=np.float32,
)


def _png_data_url(pixels: np.ndarray) -> str:
    output = BytesIO()
    Image.fromarray(pixels).save(output, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _stretch_rgb(rgb: np.ndarray) -> np.ndarray:
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError("RGB input must have shape (height, width, at least 3).")
    channels = rgb[..., :3].astype(np.float32)
    output = np.zeros(channels.shape, dtype=np.uint8)
    if np.issubdtype(rgb.dtype, np.integer) and float(np.nanmax(channels)) > 1:
        return np.clip(channels, 0, 255).astype(np.uint8)
    for channel in range(3):
        finite = channels[..., channel][np.isfinite(channels[..., channel])]
        if finite.size == 0:
            continue
        low, high = np.percentile(finite, [1, 99])
        if high <= low:
            high = low + 1
        normalized = (channels[..., channel] - low) / (high - low)
        output[..., channel] = np.clip(normalized * 255, 0, 255).astype(np.uint8)
    return output


def _colorize_delta(delta_r: np.ndarray, valid_mask: np.ndarray, threshold: float) -> np.ndarray:
    valid = valid_mask.astype(bool) & np.isfinite(delta_r)
    display = valid & (delta_r < threshold)
    rgba = np.zeros((*delta_r.shape, 4), dtype=np.uint8)
    rgba[..., 3][display] = 255
    if not np.any(display):
        return rgba
    values = delta_r[display]
    minimum = float(np.percentile(values, 2))
    if minimum >= threshold:
        minimum = float(np.min(values))
    span = max(threshold - minimum, np.finfo(np.float32).eps)
    strength = np.clip((threshold - delta_r[display]) / span, 0, 1)
    stops = np.linspace(0, 1, len(_PLASMA_STOPS))
    for channel in range(3):
        rgba[..., channel][display] = np.interp(
            strength, stops, _PLASMA_STOPS[:, channel]
        ).astype(np.uint8)
    return rgba


def _reproject(
    source: np.ndarray,
    src_transform: Any,
    src_crs: Any,
    dst_transform: Any,
    dst_crs: str,
    width: int,
    height: int,
    resampling: Resampling,
) -> np.ndarray:
    channels_first = source.ndim == 3
    data = np.moveaxis(source, -1, 0) if channels_first else source[np.newaxis, ...]
    destination = np.zeros(
        (data.shape[0], height, width), dtype=data.dtype
    )
    for index in range(data.shape[0]):
        reproject(
            source=data[index],
            destination=destination[index],
            src_transform=src_transform,
            src_crs=src_crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            resampling=resampling,
        )
    return np.moveaxis(destination, 0, -1) if channels_first else destination[0]


def render_overlays(
    delta_r: np.ndarray,
    rgb: np.ndarray,
    valid_mask: np.ndarray,
    transform: Any,
    crs: Any,
    threshold: float = METHANE_DELTA_R_FLOOR,
    dst_crs: str = "EPSG:4326",
) -> OverlayResult:
    """Return base64 PNGs and exact NW, NE, SE, SW geographic image corners."""
    if delta_r.ndim != 2 or valid_mask.shape != delta_r.shape:
        raise ValueError("Anomaly array and validity mask must have equal 2-D shape.")
    if rgb.shape[:2] != delta_r.shape:
        raise ValueError("RGB and anomaly arrays must have matching spatial dimensions.")
    height, width = delta_r.shape
    left, bottom, right, top = array_bounds(height, width, transform)
    destination_transform, destination_width, destination_height = (
        calculate_default_transform(
            crs, dst_crs, width, height, left, bottom, right, top
        )
    )
    if destination_width < 1 or destination_height < 1:
        raise ValueError("Reprojected overlay has an empty output extent.")

    color_source = _colorize_delta(delta_r, valid_mask, threshold)
    heatmap = _reproject(
        color_source,
        transform,
        crs,
        destination_transform,
        dst_crs,
        destination_width,
        destination_height,
        Resampling.nearest,
    )
    rgb_source = _stretch_rgb(rgb)
    rgb_projected = _reproject(
        rgb_source,
        transform,
        crs,
        destination_transform,
        dst_crs,
        destination_width,
        destination_height,
        Resampling.bilinear,
    )
    rgb_png = np.concatenate(
        [
            np.clip(rgb_projected, 0, 255).astype(np.uint8),
            np.full((destination_height, destination_width, 1), 255, dtype=np.uint8),
        ],
        axis=2,
    )
    west = float(destination_transform.c)
    north = float(destination_transform.f)
    east = float(destination_transform.c + destination_width * destination_transform.a)
    south = float(destination_transform.f + destination_height * destination_transform.e)
    return OverlayResult(
        delta_r_png=_png_data_url(heatmap),
        rgb_png=_png_data_url(rgb_png),
        bounds=[
            [west, north],
            [east, north],
            [east, south],
            [west, south],
        ],
        crs=dst_crs,
    )
