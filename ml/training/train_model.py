"""Train and evaluate CareQueue waiting-time regression models."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split

ML_ROOT = Path(__file__).resolve().parents[1]
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from datasets.generate_synthetic import FEATURE_COLUMNS, generate_synthetic_dataset  # noqa: E402


def train_and_evaluate(
    dataset_path: Path | None = None,
    model_out_path: Path | None = None,
    metrics_out_path: Path | None = None,
) -> dict:
    if dataset_path and dataset_path.exists():
        df = pd.read_csv(dataset_path)
    else:
        df = generate_synthetic_dataset(n_samples=3500, seed=42)
        default_csv = ML_ROOT / "datasets" / "synthetic_queue_history.csv"
        default_csv.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(default_csv, index=False)

    X = df[FEATURE_COLUMNS]
    y = df["actual_wait_minutes"]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    candidates = {
        "LinearRegression": LinearRegression(),
        "RandomForestRegressor": RandomForestRegressor(n_estimators=120, max_depth=12, random_state=42, n_jobs=-1),
        "GradientBoostingRegressor": GradientBoostingRegressor(n_estimators=150, max_depth=4, learning_rate=0.08, random_state=42),
    }

    evaluations: dict[str, dict[str, float]] = {}
    best_name = ""
    best_model = None
    best_mae = float("inf")
    best_residuals_std = 5.0

    for name, model in candidates.items():
        model.fit(X_train, y_train)
        preds = np.clip(model.predict(X_test), 0.0, 240.0)
        mae = float(mean_absolute_error(y_test, preds))
        rmse = float(root_mean_squared_error(y_test, preds))
        r2 = float(r2_score(y_test, preds))
        resid_std = float(np.std(y_test.to_numpy() - preds))
        evaluations[name] = {
            "mae": round(mae, 3),
            "rmse": round(rmse, 3),
            "r2": round(r2, 4),
            "residual_std": round(resid_std, 3),
        }
        if mae < best_mae:
            best_mae = mae
            best_name = name
            best_model = model
            best_residuals_std = resid_std

    model_path = model_out_path or (ML_ROOT / "models" / "wait_time_model.joblib")
    model_path.parent.mkdir(parents=True, exist_ok=True)
    artifact = {
        "model": best_model,
        "model_name": best_name,
        "model_version": "1.0.0",
        "feature_columns": FEATURE_COLUMNS,
        "residual_std": round(best_residuals_std, 3),
        "evaluations": evaluations,
        "trained_on_synthetic_dev_data": True,
    }
    joblib.dump(artifact, model_path)

    metrics_path = metrics_out_path or (ML_ROOT / "evaluation" / "metrics.json")
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "selected_model": best_name,
        "feature_columns": FEATURE_COLUMNS,
        "evaluations": evaluations,
        "dataset_rows": len(df),
    }
    metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = train_and_evaluate()
    print(json.dumps(summary, indent=2))
