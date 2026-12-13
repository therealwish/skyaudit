import csv

from app.pipeline.registry_diff import compare_to_registry


def _write_facilities(path, rows):
    columns = [
        "facility_id",
        "name",
        "operator",
        "lat",
        "lon",
        "emissions_mt_co2e",
    ]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def test_registry_uses_geodesic_meters_not_degrees(tmp_path):
    csv_path = tmp_path / "facilities.csv"
    _write_facilities(
        csv_path,
        [
            {
                "facility_id": "near",
                "name": "Near facility",
                "operator": "Operator A",
                "lat": 0.0,
                "lon": 0.0027,
                "emissions_mt_co2e": 123.4,
            },
            {
                "facility_id": "far",
                "name": "Far facility",
                "operator": "Operator B",
                "lat": 0.0,
                "lon": 0.0072,
                "emissions_mt_co2e": 456.7,
            },
        ],
    )
    matches = compare_to_registry(
        [{"origin_lat": 0.0, "origin_lon": 0.0}], csv_path
    )

    assert matches[0]["registry_status"] == "REPORTED_FACILITY"
    assert matches[0]["nearest_facility"]["facility_id"] == "near"
    assert 290 < matches[0]["nearest_facility"]["distance_m"] < 310


def test_registry_marks_nearest_facility_outside_500m_as_gap(tmp_path):
    csv_path = tmp_path / "facilities.csv"
    _write_facilities(
        csv_path,
        [
            {
                "facility_id": "far",
                "name": "Far facility",
                "operator": "",
                "lat": 0.0,
                "lon": 0.0072,
                "emissions_mt_co2e": "",
            }
        ],
    )
    matches = compare_to_registry(
        [{"origin_lat": 0.0, "origin_lon": 0.0}], csv_path
    )

    assert matches[0]["registry_status"] == "UNREPORTED_GAP"
    assert 790 < matches[0]["nearest_facility"]["distance_m"] < 810
