"""Synthetic operational queue dataset generator for local ML development ONLY.

Never imported into production Chennai database seeding.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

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


def generate_synthetic_dataset(n_samples: int = 3500, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    patients_ahead = rng.integers(0, 35, size=n_samples)
    available_doctors = rng.integers(1, 6, size=n_samples)
    avg_consultation_minutes = rng.uniform(7.0, 22.0, size=n_samples)
    historical_avg_minutes = np.clip(avg_consultation_minutes + rng.normal(0.0, 2.0, size=n_samples), 5.0, 28.0)
    emergency_ahead = rng.binomial(2, 0.14, size=n_samples)
    department_workload_ratio = np.clip((patients_ahead + 1) / (available_doctors * 8.0), 0.05, 2.5)
    hour_of_day = rng.integers(8, 21, size=n_samples)
    doctors_on_break = rng.binomial(1, 0.15, size=n_samples)

    # Peak morning (9-12) and evening (17-19) slowdown factor
    peak_factor = np.where(((hour_of_day >= 9) & (hour_of_day <= 12)) | ((hour_of_day >= 17) & (hour_of_day <= 19)), 1.12, 0.97)
    effective_dur = 0.65 * historical_avg_minutes + 0.35 * avg_consultation_minutes
    base_wait = (patients_ahead * effective_dur) / available_doctors
    emergency_delay = (emergency_ahead * effective_dur * 1.35) / available_doctors
    break_delay = doctors_on_break * 7.5
    congestion_nonlinear = 2.4 * (department_workload_ratio ** 1.4)
    noise = rng.normal(0.0, 3.2, size=n_samples)

    actual_wait_minutes = np.clip(
        base_wait * peak_factor + emergency_delay + break_delay + congestion_nonlinear + noise,
        0.0,
        240.0,
    )

    return pd.DataFrame(
        {
            "patients_ahead": patients_ahead,
            "available_doctors": available_doctors,
            "avg_consultation_minutes": np.round(avg_consultation_minutes, 2),
            "historical_avg_minutes": np.round(historical_avg_minutes, 2),
            "emergency_ahead": emergency_ahead,
            "department_workload_ratio": np.round(department_workload_ratio, 3),
            "hour_of_day": hour_of_day,
            "doctors_on_break": doctors_on_break,
            "actual_wait_minutes": np.round(actual_wait_minutes, 2),
        }
    )


if __name__ == "__main__":
    out_path = Path(__file__).resolve().parent / "synthetic_queue_history.csv"
    df = generate_synthetic_dataset()
    df.to_csv(out_path, index=False)
    print(f"Generated {len(df)} synthetic rows -> {out_path}")
