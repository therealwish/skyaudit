from fastapi.testclient import TestClient

from app import main


def test_audit_and_cases_endpoints_return_json_and_overlay_fields(monkeypatch):
    fake_audit = {
        "scene": {"target": {"scene_id": "scene"}, "baseline": {"scene_id": "base"}},
        "overlays": {
            "delta_r_png": "data:image/png;base64,aGVhdA==",
            "rgb_png": "data:image/png;base64,cmdi",
            "bounds": [[-103.0, 32.0], [-102.9, 32.0], [-102.9, 31.9], [-103.0, 31.9]],
            "crs": "EPSG:4326",
        },
    }
    monkeypatch.setattr(main, "run_audit", lambda *args, **kwargs: fake_audit)
    client = TestClient(main.app)

    audit = client.get("/api/audit?lat=31.8&lon=-103.5&date=2025-01-01")
    cases = client.get("/api/cases")

    assert audit.status_code == 200
    assert audit.json()["overlays"]["delta_r_png"].startswith("data:image/png;base64,")
    assert audit.json()["overlays"]["rgb_png"].startswith("data:image/png;base64,")
    assert len(audit.json()["overlays"]["bounds"]) == 4
    assert cases.status_code == 200
    assert cases.json()["count"] == 8
    assert any(case["county"] == "Loving" for case in cases.json()["cases"])


def test_benchmark_endpoint_returns_json_metrics(monkeypatch):
    def fake_run_audit(lat, lon, requested_date, **kwargs):
        return {
            "verified_plumes": [],
            "scene": {"target": {"acquired_at": requested_date.isoformat()}},
            "cache_key": "test-cache",
        }

    monkeypatch.setattr(main, "run_audit", fake_run_audit)
    response = TestClient(main.app).get("/api/benchmark")

    assert response.status_code == 200
    result = response.json()
    assert result["total_cases"] == 8
    assert sum(result["counts"].values()) == 8
    assert result["is_scientifically_validated"] is False
