from __future__ import annotations

import pytest

from services.prediction.estimator import PredictionInput, WaitTimeEstimator


def test_baseline_and_ml_prediction_with_fallback(tmp_path):
    # Missing model path -> graceful fallback to mathematical baseline
    missing_est = WaitTimeEstimator(model_path=str(tmp_path / "missing.joblib"))
    res = missing_est.predict(
        PredictionInput(
            patients_ahead=6,
            available_doctors=2,
            avg_consultation_minutes=10.0,
            has_historical_data=True,
        )
    )
    assert res["method"] == "baseline"
    assert res["is_estimate"] is True
    assert res["estimated_wait_minutes"] == 30.0
    assert res["wait_min"] < res["estimated_wait_minutes"] < res["wait_max"]

    # Real trained model path
    default_est = WaitTimeEstimator()
    ml_res = default_est.predict(
        PredictionInput(
            patients_ahead=8,
            available_doctors=2,
            avg_consultation_minutes=12.0,
            historical_avg_minutes=13.0,
            emergency_ahead=1,
            hour_of_day=10,
            has_historical_data=True,
        )
    )
    assert ml_res["method"] == "ml"
    assert ml_res["is_estimate"] is True
    assert ml_res["estimated_wait_minutes"] > 0


@pytest.mark.asyncio
async def test_prediction_api_endpoint(client):
    resp = await client.post(
        "/api/v1/predictions/estimate",
        json={
            "patients_ahead": 4,
            "available_doctors": 2,
            "avg_consultation_minutes": 10.0,
            "has_historical_data": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["method"] == "baseline"
    assert body["note"] == "Estimate based on current queue only"
