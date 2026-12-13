import base64
from io import BytesIO

import numpy as np
from affine import Affine
from PIL import Image

from app.pipeline.overlays import render_overlays


def test_overlays_are_georeferenced_pngs_with_exact_maplibre_bounds():
    delta_r = np.full((32, 32), -0.01, dtype=np.float32)
    delta_r[12:20, 12:20] = -0.12
    rgb = np.zeros((32, 32, 3), dtype=np.uint8)
    rgb[..., 0] = 100
    rgb[..., 1] = 140
    rgb[..., 2] = 180
    valid = np.ones(delta_r.shape, dtype=bool)
    valid[0, 0] = False

    overlays = render_overlays(
        delta_r,
        rgb,
        valid,
        Affine(20, 0, 500_000, 0, -20, 3_600_000),
        "EPSG:32613",
    )

    assert overlays.crs == "EPSG:4326"
    assert len(overlays.bounds) == 4
    west_north, east_north, east_south, west_south = overlays.bounds
    assert west_north[0] < east_north[0]
    assert west_north[1] > west_south[1]
    assert east_north[1] == west_north[1]
    assert east_south[1] == west_south[1]
    for value in (overlays.delta_r_png, overlays.rgb_png):
        header, encoded = value.split(",", maxsplit=1)
        assert header == "data:image/png;base64"
        image_bytes = base64.b64decode(encoded)
        image = Image.open(BytesIO(image_bytes))
        assert image.format == "PNG"
        assert image.size[0] > 0 and image.size[1] > 0
    heatmap = Image.open(BytesIO(base64.b64decode(overlays.delta_r_png.split(",", 1)[1])))
    assert heatmap.mode == "RGBA"
    assert heatmap.getchannel("A").getbbox() is not None


def test_heatmap_alpha_is_empty_when_no_negative_anomalies_meet_threshold():
    delta_r = np.zeros((8, 8), dtype=np.float32)
    result = render_overlays(
        delta_r,
        np.ones((8, 8, 3), dtype=np.float32),
        np.ones((8, 8), dtype=bool),
        Affine(20, 0, 500_000, 0, -20, 3_600_000),
        "EPSG:32613",
    )
    image = Image.open(BytesIO(base64.b64decode(result.delta_r_png.split(",", 1)[1])))
    assert image.getchannel("A").getbbox() is None
