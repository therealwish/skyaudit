# SkyAudit

SkyAudit is a research prototype for inspecting Sentinel-2 SWIR anomalies
against historical wind and EPA GHGRP facility locations. Phases 1 and 2
implement the real-data pipeline, PNG overlays, FastAPI endpoints, exploratory
reference cases, and local demo caches. Phase 3 adds a Next.js/MapLibre
dashboard for exploring curated and custom audits, evidence, and benchmark
limitations.

## Setup

Use Python 3.11 or newer. From the project root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

## Tests

```powershell
Set-Location backend
python -m pytest
```

Synthetic unit-test arrays verify calculations only; they are never presented
as satellite observations or methane detections.

## EPA facility data

Fetches the latest annual workbook and reported parent-company workbook from
EPA's official GHGRP data page, then exports oil-and-gas facilities in Texas
and New Mexico to `backend\data\epa_facilities.csv`:

```powershell
python backend\scripts\fetch_epa_ghgrp.py
```

The export is derived from real EPA data. Its `operator` field contains the
parent companies EPA reports for the facility (which are not necessarily the
on-site operator); missing EPA parent-company records remain blank. If EPA
changes its workbook format, the fetch script fails with an explicit
diagnostic rather than substituting sample records.

## Live satellite / wind pipeline

After obtaining the EPA export, run an audit for any ROI and requested date:

```powershell
python backend\scripts\live_audit.py --lat 31.8 --lon -103.5 --date 2023-06-15
```

Coordinates designate an area of interest, not a confirmed plume or facility.
The output includes scene IDs and timestamps, valid-pixel percentage, candidate
anomalies, wind screening, nearest-facility distance, and caveats. Candidates
come from the requested Sentinel-2 observations and are algorithmic results;
they are not independent confirmation of methane.

## Initial live-data checks

The Phase 1 CLI was run for 2023-06-15 at a Permian ROI
(`31.8, -103.5`) and the EIA-860-listed West of the Pecos Solar plant
(`31.4308, -103.7289`; [official EIA-860 data](https://www.eia.gov/electricity/data/eia860/)).
The solar ROI produced two candidates that passed the wind-alignment
thresholds. Because they occur within the solar-site ROI, they are a concrete
false-positive warning, not validated methane detections. See the CLI output's
scene metadata and limitations before interpreting any candidate.

## API

Start the backend from the `backend` directory:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The API enables CORS for `http://localhost:3000` and
`http://127.0.0.1:3000` by default. Override these origins with a comma-separated
`SKYAUDIT_CORS_ORIGINS` environment variable.

* `GET /api/audit?lat=31.8&lon=-103.5&date=2023-06-15` returns target and
  baseline scene metadata, wind, verified candidates, rejected artifacts,
  registry matches, nearby facilities, GeoJSON, and base64 PNG heatmap/RGB
  overlays with the exact northwest/northeast/southeast/southwest image bounds.
* `GET /api/cases` returns the curated case list and whether each case has a
  disk cache.
* `GET /api/benchmark` evaluates the curated cases using site-level distances,
  reporting TP/FP/TN/FN, precision, recall, and per-case evidence.

## Frontend

Use Node.js 20.9 or newer. In one terminal, start the API from the project root:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In a second terminal, install the frontend dependencies and start Next.js:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The frontend defaults to the API at
`http://127.0.0.1:8000`; set `NEXT_PUBLIC_API_BASE` before starting Next.js to
use a different API origin. The case selector loads locally cached demo audits.
Custom coordinates and dates use the live audit endpoint and may take longer
while scenes are retrieved and processed.

The dashboard uses MapLibre GL JS with OpenStreetMap raster tiles
([© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)).
The ΔR and natural-color overlays are the georeferenced PNGs returned by the
API. The honesty/benchmark panel displays the same case-level results as
`/api/benchmark`.

To build and run the production frontend:

```powershell
Set-Location frontend
npm run build
npm start
```

Prepare instant demo responses from real endpoints and imagery:

```powershell
python backend\scripts\prepare_demo_cache.py
```

This writes one JSON response per case under `backend\cache\`. The cache is
git-ignored because it contains large, regenerable imagery. To refresh existing
entries, add `--refresh`.

## Exploratory references and benchmark

`backend\data\ground_truth.json` contains four Carbon Mapper methane plume
observations in Permian Basin counties (including Loving County), plus four
real land-use controls: two EIA-listed solar installations, an OSM-mapped
quarry, and an OSM-mapped urban retail building. The plume coordinates are
representative points of public Carbon Mapper plume footprints. Carbon Mapper
does not attribute these selected plume events to a particular nearby
GHGRP-listed facility; each nearest-facility entry is context only.

Carbon Mapper data are used under its published non-commercial terms, with
required attribution and share-alike treatment for redistributed data and
derivatives. See [Carbon Mapper's terms](https://carbonmapper.org/terms) before
redistributing or using the dataset outside the stated climate-mitigation
purpose. Control land use is documented, but no control is independently
verified methane-free. Methane events are intermittent, and a nearby
Sentinel-2 scene may be up to 14 days from a reference observation.

The live Phase 2 run returned **TP=1, FP=2, TN=2, FN=3**, exploratory
**precision=0.33** and **recall=0.25** under a 750 m site-match radius and a
14-day positive-reference time window. These are computed from the actual
cached audits, but they are **not scientifically validated detector metrics**:
positive observations may not persist to the Sentinel-2 overpass, the controls
are not verified negatives, and wind-screened candidates are not confirmed
methane detections. See `/api/benchmark` for the dated scene IDs, offsets, and
per-case distances.

## Method and limitations

The Phase 1 pipeline selects a target scene within ±14 days, then a baseline
30–180 days before it (favoring the same MGRS tile). It aligns 20 m assets,
masks invalid/SCL pixels, estimates a per-scene Band 12 to Band 11 scale,
segments negative temporal anomalies with a MAD threshold, and screens
elongated candidates against Open-Meteo's historical 10 m wind direction. An
explicit Haversine calculation in DuckDB reports distances in meters to the
nearest exported GHGRP facility.

This is not a validated operational methane detector. Sentinel-2 has 20 m SWIR
pixels and can miss weak or small sources; clouds, surface moisture, bright
surfaces, flares, acquisition geometry, and wind uncertainty may cause false
positives or omissions. Wind alignment is not source attribution. GHGRP's
reporting scope and thresholds mean absence from its registry is not proof of
unreported emissions. All future benchmark claims must use documented
observations and disclose the limits of their ground truth.

## AI coding tools

Implementation was assisted by GitHub Copilot using the Copilot SDK in Visual
Studio Code. Human review and local tests/builds were used to validate the
result; the scientific data, measurements, and benchmark limitations are
documented separately above.
