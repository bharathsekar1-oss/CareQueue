"""Development-only live queue simulator for Chennai demo facilities.

NEVER active in production. Only produces simulated queue metrics for hospitals
explicitly tagged as demo/simulated when running in
`environment == "development"` or `demo_mode == True`.
"""
from __future__ import annotations

import hashlib
import math
import time
from datetime import datetime, timezone

from shared.config import get_settings


def is_demo_simulation_enabled() -> bool:
    settings = get_settings()
    return settings.environment.lower() == "development" or settings.demo_mode


def get_simulated_queue_metrics(
    *,
    hospital_slug: str,
    avg_consultation_minutes: float = 12.0,
    real_waiting_count: int = 0,
    doctors_count: int = 2,
) -> dict[str, int | float | bool]:
    """Return simulated waiting count and estimated wait time that drift every ~20s.

    If real tokens exist in the DB (`real_waiting_count > 0`), they are added on top
    so live interactions in dev are immediately reflected.
    """
    digest = int(hashlib.sha256(hospital_slug.encode("utf-8")).hexdigest()[:8], 16)
    base_profiles = [
        (12, 45),
        (5, 20),
        (18, 70),
        (3, 12),
        (8, 30),
        (15, 55),
    ]
    base_waiting, _ = base_profiles[digest % len(base_profiles)]

    bucket = int(time.time() // 20)
    phase = (digest % 17) + bucket * 0.7
    delta = round(3 * math.sin(phase))
    sim_waiting = max(1, base_waiting + delta) + real_waiting_count

    eff_doctors = max(1, doctors_count)
    est_wait = max(
        5,
        int(round((sim_waiting * avg_consultation_minutes) / eff_doctors)),
    )

    return {
        "current_queue_length": sim_waiting,
        "estimated_wait_minutes": est_wait,
        "avg_consultation_minutes": round(avg_consultation_minutes, 1),
        "is_demo": True,
        "is_simulated": True,
    }


def get_simulated_department_metrics(
    *,
    hospital_slug: str,
    dept_code: str,
    avg_consultation_minutes: float = 12.0,
    real_waiting_count: int = 0,
    real_current_token: str | None = None,
    doctors_count: int = 1,
) -> dict[str, str | int | float | bool]:
    """Return simulated per-department queue metrics for DEMO MODE."""
    seed_key = f"{hospital_slug}:{dept_code}"
    digest = int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:8], 16)
    bucket = int(time.time() // 20)
    base_waiting = 2 + (digest % 11)
    delta = round(2 * math.sin((digest % 13) + bucket * 0.6))
    sim_waiting = max(1, base_waiting + delta) + real_waiting_count

    served_seq = 1 + ((digest + bucket) % 9)
    current_token = real_current_token or f"{dept_code}-{served_seq:03d} (Sim)"

    eff_doctors = max(1, doctors_count)
    est_wait = max(5, int(round((sim_waiting * avg_consultation_minutes) / eff_doctors)))
    queue_status = "BUSY" if sim_waiting >= 12 else "OPEN"

    return {
        "waiting_count": sim_waiting,
        "current_token_number": current_token,
        "avg_consultation_minutes": round(avg_consultation_minutes, 1),
        "estimated_wait_minutes": est_wait,
        "queue_status": queue_status,
        "last_updated_at": datetime.now(timezone.utc).isoformat(),
        "is_simulated": True,
    }
