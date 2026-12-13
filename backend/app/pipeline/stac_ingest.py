"""Sentinel-2 scene selection, reprojection, and validity masking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import math
from typing import Any

import numpy as np
import planetary_computer
import rasterio
from pystac_client import Client
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import Window, from_bounds

from app.config import (
    BASELINE_MAX_DAYS,
    BASELINE_MIN_DAYS,
    MAX_MASKED_FRACTION,
    MAX_TILE_CLOUD_COVER,
    ROI_SIZE_METERS,
    TARGET_SEARCH_DAYS,
)

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"
MASKED_SCL_CLASSES = (0, 1, 3, 6, 8, 9, 10)


class SatelliteDataError(RuntimeError):
    """Raised when the requested ROI cannot be supported by satellite data."""


@dataclass(frozen=True)
class SceneMetadata:
    scene_id: str
    acquired_at: datetime
    cloud_cover: float
    mgrs_tile: str | None
    processing_baseline: str | None


@dataclass
class IngestResult:
    target_b11: np.ndarray
    target_b12: np.ndarray
    baseline_b11: np.ndarray
    baseline_b12: np.ndarray
    rgb: np.ndarray
    valid_mask: np.ndarray
    transform: Any
    crs: Any
    target: SceneMetadata
    baseline: SceneMetadata
    valid_pixel_percent: float


def _roi_bbox(lat: float, lon: float, size_m: int = ROI_SIZE_METERS) -> list[float]:
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError("Latitude and longitude are outside valid WGS84 bounds.")
    half_size = size_m / 2
    lat_delta = half_size / 111_320
    lon_delta = half_size / (111_320 * max(math.cos(math.radians(lat)), 1e-6))
    return [lon - lon_delta, lat - lat_delta, lon + lon_delta, lat + lat_delta]


def _metadata(item: Any) -> SceneMetadata:
    props = item.properties
    acquired = props.get("datetime")
    if acquired is None:
        raise SatelliteDataError(f"STAC scene {item.id} has no acquisition timestamp.")
    if isinstance(acquired, str):
        acquired = datetime.fromisoformat(acquired.replace("Z", "+00:00"))
    if acquired.tzinfo is None:
        acquired = acquired.replace(tzinfo=timezone.utc)
    return SceneMetadata(
        scene_id=item.id,
        acquired_at=acquired.astimezone(timezone.utc),
        cloud_cover=float(props.get("eo:cloud_cover", 100.0)),
        mgrs_tile=props.get("s2:mgrs_tile"),
        processing_baseline=props.get("s2:processing_baseline"),
    )


def _item_time(item: Any) -> datetime:
    return _metadata(item).acquired_at


def select_scene_pair(
    lat: float,
    lon: float,
    requested_date: date,
    catalog: Any | None = None,
) -> tuple[Any, Any]:
    """Select the closest target and a clean, preferably same-tile baseline."""
    catalog = catalog or Client.open(
        STAC_URL, modifier=planetary_computer.sign_inplace
    )
    bbox = _roi_bbox(lat, lon)
    target_start = requested_date - timedelta(days=TARGET_SEARCH_DAYS)
    target_end = requested_date + timedelta(days=TARGET_SEARCH_DAYS)
    target_items = list(
        catalog.search(
            collections=[COLLECTION],
            bbox=bbox,
            datetime=f"{target_start.isoformat()}/{target_end.isoformat()}",
            query={"eo:cloud_cover": {"lt": MAX_TILE_CLOUD_COVER}},
        ).items()
    )
    if not target_items:
        raise SatelliteDataError(
            f"No Sentinel-2 L2A scene with cloud cover below "
            f"{MAX_TILE_CLOUD_COVER:g}% was found within ±{TARGET_SEARCH_DAYS} days."
        )

    def target_rank(item: Any) -> tuple[float, float, str]:
        metadata = _metadata(item)
        day_delta = abs((metadata.acquired_at.date() - requested_date).days)
        return (day_delta, metadata.cloud_cover, metadata.scene_id)

    target = min(target_items, key=target_rank)
    target_meta = _metadata(target)
    baseline_start = (target_meta.acquired_at - timedelta(days=BASELINE_MAX_DAYS)).date()
    baseline_end = (target_meta.acquired_at - timedelta(days=BASELINE_MIN_DAYS)).date()
    baseline_items = list(
        catalog.search(
            collections=[COLLECTION],
            bbox=bbox,
            datetime=f"{baseline_start.isoformat()}/{baseline_end.isoformat()}",
            query={"eo:cloud_cover": {"lt": MAX_TILE_CLOUD_COVER}},
        ).items()
    )
    if not baseline_items:
        raise SatelliteDataError(
            f"No clean baseline scene was found {BASELINE_MIN_DAYS}–"
            f"{BASELINE_MAX_DAYS} days before {target_meta.acquired_at.date()}."
        )
    baseline_items.sort(
        key=lambda item: (
            0 if _metadata(item).mgrs_tile == target_meta.mgrs_tile else 1,
            _metadata(item).cloud_cover,
            -_item_time(item).timestamp(),
            _metadata(item).scene_id,
        )
    )
    return target, baseline_items[0]


def _window_for_bbox(dataset: rasterio.io.DatasetReader, bbox: list[float]) -> Window:
    transformer = Transformer.from_crs("EPSG:4326", dataset.crs, always_xy=True)
    west, south = transformer.transform(bbox[0], bbox[1])
    east, north = transformer.transform(bbox[2], bbox[3])
    raw_window = from_bounds(west, south, east, north, dataset.transform)
    window = raw_window.round_offsets().round_lengths()
    clipped = window.intersection(Window(0, 0, dataset.width, dataset.height))
    if clipped.width <= 0 or clipped.height <= 0:
        raise SatelliteDataError(f"Requested ROI does not intersect asset {dataset.name}.")
    return clipped


def _reflectance(
    data: np.ndarray, dataset: rasterio.io.DatasetReader, baseline: str | None
) -> np.ndarray:
    raw = data.astype(np.float32)
    scale = float(dataset.scales[0]) if dataset.scales else 1.0
    offset = float(dataset.offsets[0]) if dataset.offsets else 0.0
    if not math.isfinite(scale) or scale == 0:
        raise SatelliteDataError(f"Invalid reflectance scale in {dataset.name}.")

    # PB 04+ introduced a +1000 DN offset; honor explicit asset offsets first.
    if baseline and _baseline_at_least_4(baseline) and offset == 0 and abs(scale) <= 0.01:
        raw -= 1000.0
    reflectance = raw * scale + offset
    reflectance[~np.isfinite(reflectance) | (raw <= 0)] = np.nan
    return reflectance


def _baseline_at_least_4(value: str) -> bool:
    try:
        return float(value) >= 4.0
    except (TypeError, ValueError):
        return False


def _read_asset(
    item: Any,
    asset_key: str,
    bbox: list[float],
    template: tuple[int, int, Any, Any] | None = None,
    categorical: bool = False,
) -> tuple[np.ndarray, Any, Any]:
    if asset_key not in item.assets:
        raise SatelliteDataError(f"Scene {item.id} is missing the {asset_key} asset.")
    asset = item.assets[asset_key]
    with rasterio.open(asset.href) as src:
        window = _window_for_bbox(src, bbox)
        array = src.read(1, window=window, masked=False)
        transform = src.window_transform(window)
        source_crs = src.crs
        if asset_key in ("B11", "B12"):
            array = _reflectance(array, src, item.properties.get("s2:processing_baseline"))

        if template is None:
            return array, transform, source_crs
        height, width, target_transform, target_crs = template
        dtype = array.dtype
        destination = np.full(
            (height, width),
            0 if categorical else np.nan,
            dtype=dtype if categorical else np.float32,
        )
        reproject(
            source=array,
            destination=destination,
            src_transform=transform,
            src_crs=source_crs,
            dst_transform=target_transform,
            dst_crs=target_crs,
            resampling=Resampling.nearest if categorical else Resampling.bilinear,
            src_nodata=None if categorical else np.nan,
            dst_nodata=0 if categorical else np.nan,
        )
        return destination, target_transform, target_crs


def _read_rgb(
    item: Any,
    bbox: list[float],
    template: tuple[int, int, Any, Any],
) -> np.ndarray:
    """Read the scene visual asset, falling back to aligned Sentinel RGB bands."""
    if "visual" not in item.assets:
        bands = [
            _read_asset(item, band, bbox, template=template)[0]
            for band in ("B04", "B03", "B02")
        ]
        return np.stack(bands, axis=-1)

    height, width, target_transform, target_crs = template
    with rasterio.open(item.assets["visual"].href) as src:
        if src.count < 3:
            raise SatelliteDataError(
                f"Scene {item.id} visual asset has fewer than three color bands."
            )
        window = _window_for_bbox(src, bbox)
        source = src.read((1, 2, 3), window=window)
        source_transform = src.window_transform(window)
        destination = np.zeros((3, height, width), dtype=np.float32)
        for index in range(3):
            reproject(
                source=source[index],
                destination=destination[index],
                src_transform=source_transform,
                src_crs=src.crs,
                dst_transform=target_transform,
                dst_crs=target_crs,
                resampling=Resampling.bilinear,
            )
    return np.moveaxis(destination, 0, -1)


def load_scene_pair(lat: float, lon: float, requested_date: date) -> IngestResult:
    target_item, baseline_item = select_scene_pair(lat, lon, requested_date)
    bbox = _roi_bbox(lat, lon)

    target_b11, transform, crs = _read_asset(target_item, "B11", bbox)
    height, width = target_b11.shape
    template = (height, width, transform, crs)
    target_b12, _, _ = _read_asset(target_item, "B12", bbox, template=template)
    target_scl, _, _ = _read_asset(
        target_item, "SCL", bbox, template=template, categorical=True
    )
    baseline_b11, _, _ = _read_asset(baseline_item, "B11", bbox, template=template)
    baseline_b12, _, _ = _read_asset(baseline_item, "B12", bbox, template=template)
    baseline_scl, _, _ = _read_asset(
        baseline_item, "SCL", bbox, template=template, categorical=True
    )
    rgb = _read_rgb(target_item, bbox, template)

    valid = (
        ~np.isin(target_scl, MASKED_SCL_CLASSES)
        & ~np.isin(baseline_scl, MASKED_SCL_CLASSES)
        & np.isfinite(target_b11)
        & np.isfinite(target_b12)
        & np.isfinite(baseline_b11)
        & np.isfinite(baseline_b12)
        & (target_b11 > 0)
        & (target_b12 > 0)
        & (baseline_b11 > 0)
        & (baseline_b12 > 0)
    )
    valid_percent = float(valid.mean() * 100.0) if valid.size else 0.0
    masked_fraction = 1.0 - (valid_percent / 100.0)
    if masked_fraction > MAX_MASKED_FRACTION:
        raise SatelliteDataError(
            f"ROI rejected: {masked_fraction:.1%} of pixels are masked "
            f"(maximum allowed {MAX_MASKED_FRACTION:.0%})."
        )
    return IngestResult(
        target_b11=target_b11,
        target_b12=target_b12,
        baseline_b11=baseline_b11,
        baseline_b12=baseline_b12,
        rgb=rgb,
        valid_mask=valid,
        transform=transform,
        crs=crs,
        target=_metadata(target_item),
        baseline=_metadata(baseline_item),
        valid_pixel_percent=valid_percent,
    )
