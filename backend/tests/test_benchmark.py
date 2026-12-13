from app.pipeline.benchmark import evaluate_cases


def test_exploratory_benchmark_computes_counts_and_metrics_from_real_audits():
    cases = [
        {"case_id": "p1", "site": "Positive 1", "label": "positive", "lat": 31.0, "lon": -103.0, "date": "2025-01-01"},
        {"case_id": "p2", "site": "Positive 2", "label": "positive", "lat": 31.0, "lon": -103.0, "date": "2025-01-01"},
        {"case_id": "n1", "site": "Control 1", "label": "negative_control", "lat": 31.0, "lon": -103.0, "date": "2025-01-01"},
        {"case_id": "n2", "site": "Control 2", "label": "negative_control", "lat": 31.0, "lon": -103.0, "date": "2025-01-01"},
    ]
    audits = {
        "p1": {"verified_plumes": [{"origin_lat": 31.001, "origin_lon": -103.0}]},
        "p2": {"verified_plumes": []},
        "n1": {"verified_plumes": [{"origin_lat": 31.001, "origin_lon": -103.0}]},
        "n2": {"verified_plumes": []},
    }

    result = evaluate_cases(cases, lambda case: audits[case["case_id"]])

    assert result["counts"] == {"TP": 1, "FP": 1, "TN": 1, "FN": 1}
    assert result["precision"] == 0.5
    assert result["recall"] == 0.5
    assert result["is_scientifically_validated"] is False
    assert result["total_cases"] == 4
    assert result["evaluated_cases"] == 4


def test_positive_observation_outside_temporal_tolerance_is_not_scored():
    cases = [
        {
            "case_id": "stale-observation",
            "site": "Stale reference",
            "label": "positive",
            "lat": 31.0,
            "lon": -103.0,
            "date": "2025-01-01",
            "observation": {"date": "2025-01-01"},
        }
    ]
    result = evaluate_cases(
        cases,
        lambda _: {
            "verified_plumes": [],
            "scene": {"target": {"acquired_at": "2025-01-20T17:00:00+00:00"}},
        },
        reference_date_tolerance_days=14,
    )

    assert result["counts"] == {"TP": 0, "FP": 0, "TN": 0, "FN": 0}
    assert result["not_evaluable_cases"] == 1
    assert result["sites"][0]["outcome"] == "NOT_EVALUABLE"
