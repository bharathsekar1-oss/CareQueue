from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from shared.config import get_settings

FEATURE_COLUMNS = [
    "patients_ahead",
    "available_doctors",
    "avg_consultation_minutes",
    "historical_avg_minutes",
    "emergency_ahead",
    "department_workload_ratio",
    "hour_of_day",
    "doctors_on_break",
]


@dataclass
class PredictionInput:
    patients_ahead: int
    available_doctors: int
    avg_consultation_minutes: float
    historical_avg_minutes: float | None = None
    emergency_ahead: int = 0
    department_workload_ratio: float | None = None
    hour_of_day: int | None = None
    doctors_on_break: int = 0
    has_historical_data: bool = False


class WaitTimeEstimator:
    """Combines mathematical baseline with Scikit-learn ML inference and explicit uncertainty bounds."""

    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = Path(model_path or get_settings().prediction_model_path)
        self._artifact: dict[str, Any] | None = None
        self._load_attempted = False

    def _ensure_model(self) -> dict[str, Any] | None:
        if self._load_attempted:
            return self._artifact
        self._load_attempted = True
        if self.model_path.exists():
            try:
                self._artifact = joblib.load(self.model_path)
            except Exception:
                self._artifact = None
        return self._artifact

    def reload(self) -> None:
        self._load_attempted = False
        self._artifact = None
        self._ensure_model()

    def estimate_baseline(self, data: PredictionInput) -> dict[str, Any]:
        eff_dur = data.historical_avg_minutes if data.historical_avg_minutes else data.avg_consultation_minutes
        eff_dur = max(3.0, float(eff_dur))
        capacity = max(1, int(data.available_doctors))
        workload = (max(0, data.patients_ahead) * eff_dur) + (max(0, data.emergency_ahead) * eff_dur * 1.35)
        break_buffer = max(0, data.doctors_on_break) * 7.5
        raw_minutes = (workload / capacity) + break_buffer

        if data.available_doctors <= 0:
            # No doctor currently marked available: still return baseline capacity=1 with wider uncertainty
            raw_minutes += 15.0
            spread = max(8.0, raw_minutes * 0.35)
        else:
            spread = max(4.0, raw_minutes * 0.22)

        point = round(max(0.0, raw_minutes), 1)
        w_min = round(max(0.0, point - spread), 1)
        w_max = round(point + spread, 1)

        note = (
            "Estimate based on current queue only"
            if not data.has_historical_data
            else "Baseline capacity estimate"
        )
        return {
            "estimated_wait_minutes": point,
            "wait_min": w_min,
            "wait_max": w_max,
            "method": "baseline",
            "model_name": "mathematical_baseline",
            "model_version": "v1",
            "confidence_label": "low_history" if not data.has_historical_data else "medium",
            "is_estimate": True,
            "note": note,
            "disclaimer": "Estimated waiting time only — not a guarantee or clinical triage.",
        }

    def predict(self, data: PredictionInput) -> dict[str, Any]:
        artifact = self._ensure_model()
        if artifact is None or not data.has_historical_data or data.available_doctors <= 0:
            return self.estimate_baseline(data)

        hour = data.hour_of_day if data.hour_of_day is not None else datetime.now(timezone.utc).hour
        hist_avg = data.historical_avg_minutes if data.historical_avg_minutes else data.avg_consultation_minutes
        workload_ratio = (
            data.department_workload_ratio
            if data.department_workload_ratio is not None
            else (data.patients_ahead + 1) / max(1, data.available_doctors * 8.0)
        )

        row = pd.DataFrame(
            [
                {
                    "patients_ahead": max(0, int(data.patients_ahead)),
                    "available_doctors": max(1, int(data.available_doctors)),
                    "avg_consultation_minutes": float(data.avg_consultation_minutes),
                    "historical_avg_minutes": float(hist_avg),
                    "emergency_ahead": max(0, int(data.emergency_ahead)),
                    "department_workload_ratio": float(workload_ratio),
                    "hour_of_day": int(hour),
                    "doctors_on_break": max(0, int(data.doctors_on_break)),
                }
            ],
            columns=FEATURE_COLUMNS,
        )
        try:
            model = artifact["model"]
            pred = float(np.clip(model.predict(row)[0], 0.0, 240.0))
            resid_std = float(artifact.get("residual_std", 5.0))
            spread = max(3.5, 1.28 * resid_std)
            point = round(pred, 1)
            return {
                "estimated_wait_minutes": point,
                "wait_min": round(max(0.0, point - spread), 1),
                "wait_max": round(point + spread, 1),
                "method": "ml",
                "model_name": str(artifact.get("model_name", "ml_regressor")),
                "model_version": str(artifact.get("model_version", "1.0.0")),
                "confidence_label": "high" if data.patients_ahead <= 20 else "medium",
                "is_estimate": True,
                "note": "ML estimate trained on operational features",
                "disclaimer": "Estimated waiting time only — not a guarantee or clinical triage.",
            }
        except Exception:
            return self.estimate_baseline(data)


_estimator: WaitTimeEstimator | None = None


def get_estimator() -> WaitTimeEstimator:
    global _estimator
    if _estimator is None:
        _estimator = WaitTimeEstimator()
    return _estimator
