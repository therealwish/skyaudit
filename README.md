# SkyAudit — Phase 1

SkyAudit is a research prototype for inspecting Sentinel-2 SWIR anomalies against
historical wind and EPA GHGRP facility locations. Phase 1 implements the
scientific pipeline and its unit tests; API, benchmark, and frontend work are
intentionally not included yet.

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

The unit tests use deterministic arrays only to verify calculations; they do
not generate or display detections as real observations.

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
