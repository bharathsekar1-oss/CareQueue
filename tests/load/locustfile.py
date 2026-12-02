"""
CareQueue – Locust Load Test Suite
===================================
Scenarios:
  1. PatientQueueUser     – Register → find hospital → generate token → poll queue
  2. DoctorConsultUser    – Login as doctor → call next patient → complete consultation
  3. StaffReceptionUser   – Walk-in registration → manage queue
  4. PublicDisplayUser    – Public queue display polling (no auth)

Usage:
  pip install locust
  locust -f tests/load/locustfile.py --host http://localhost:80 \
         --users 50 --spawn-rate 5 --run-time 2m
  # Or headless:
  locust -f tests/load/locustfile.py --host http://localhost:80 \
         --users 50 --spawn-rate 5 --run-time 2m --headless \
         --csv=tests/load/results/locust

NOTE: Run against the DEMO seed database (backend/shared/demo_seed.py).
      Results represent performance on this dev machine + SQLite backend
      and are NOT production benchmarks.
"""
from __future__ import annotations

import random
import string
import time
import uuid
from locust import HttpUser, TaskSet, between, task, events


# ── Helpers ────────────────────────────────────────────────

def random_email() -> str:
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"loadtest+{suffix}@carequeue-test.local"


def random_phone() -> str:
    return f"9{random.randint(100000000, 999999999)}"


DEMO_HOSPITAL_ID: str | None = None
DEMO_DEPT_ID: str | None = None
DOCTOR_CREDENTIALS = {"email": "doctor@carequeue.local", "password": "Doctor123!"}
STAFF_CREDENTIALS = {"email": "staff@carequeue.local", "password": "Staff123!"}


# ── Patient Task Sets ───────────────────────────────────────

class PatientTasks(TaskSet):
    token: dict | None = None
    access_token: str | None = None

    def on_start(self):
        """Register a new patient and get a token."""
        email = random_email()
        payload = {
            "email": email,
            "password": "LoadTest123!",
            "full_name": "Load Test Patient",
            "phone": random_phone(),
            "consent_dpdp": True,
        }
        resp = self.client.post("/api/v1/auth/register", json=payload)
        if resp.status_code == 201:
            data = resp.json()
            self.access_token = data.get("access_token")
        else:
            # Try login if already registered
            resp2 = self.client.post("/api/v1/auth/login",
                                     json={"email": email, "password": "LoadTest123!"})
            if resp2.status_code == 200:
                self.access_token = resp2.json().get("access_token")

    def _auth_header(self) -> dict:
        return {"Authorization": f"Bearer {self.access_token}"} if self.access_token else {}

    @task(3)
    def browse_hospitals(self):
        """Find hospitals near Chennai."""
        self.client.get(
            "/api/v1/hospitals/nearby?lat=13.0827&lon=80.2707&radius_km=10",
            headers=self._auth_header(),
            name="/api/v1/hospitals/nearby",
        )

    @task(2)
    def view_hospital_detail(self):
        if DEMO_HOSPITAL_ID:
            self.client.get(
                f"/api/v1/hospitals/{DEMO_HOSPITAL_ID}",
                headers=self._auth_header(),
                name="/api/v1/hospitals/[id]",
            )

    @task(1)
    def generate_token(self):
        """Generate a queue token (most expensive operation)."""
        if not DEMO_HOSPITAL_ID or not DEMO_DEPT_ID or not self.access_token:
            return
        resp = self.client.post(
            "/api/v1/queues/tokens",
            json={
                "hospital_id": DEMO_HOSPITAL_ID,
                "department_id": DEMO_DEPT_ID,
                "visit_reason": "Routine checkup",
            },
            headers=self._auth_header(),
            name="/api/v1/queues/tokens (generate)",
        )
        if resp.status_code == 201:
            self.token = resp.json()

    @task(5)
    def poll_queue_position(self):
        """Check current queue position – high-frequency polling."""
        if self.token:
            self.client.get(
                f"/api/v1/queues/tokens/{self.token['id']}",
                headers=self._auth_header(),
                name="/api/v1/queues/tokens/[id]",
            )

    @task(2)
    def get_prediction(self):
        if DEMO_DEPT_ID and self.access_token:
            self.client.get(
                f"/api/v1/predictions?department_id={DEMO_DEPT_ID}",
                headers=self._auth_header(),
                name="/api/v1/predictions",
            )


# ── Doctor Task Sets ────────────────────────────────────────

class DoctorTasks(TaskSet):
    access_token: str | None = None

    def on_start(self):
        resp = self.client.post("/api/v1/auth/login", json=DOCTOR_CREDENTIALS)
        if resp.status_code == 200:
            self.access_token = resp.json().get("access_token")

    def _auth_header(self) -> dict:
        return {"Authorization": f"Bearer {self.access_token}"} if self.access_token else {}

    @task(3)
    def view_waiting_patients(self):
        if DEMO_DEPT_ID:
            self.client.get(
                f"/api/v1/queues/departments/{DEMO_DEPT_ID}/waiting",
                headers=self._auth_header(),
                name="/api/v1/queues/departments/[id]/waiting",
            )

    @task(1)
    def call_next_patient(self):
        if DEMO_DEPT_ID:
            self.client.post(
                f"/api/v1/queues/departments/{DEMO_DEPT_ID}/call-next",
                headers=self._auth_header(),
                name="/api/v1/queues/call-next",
            )


# ── Staff Task Sets ─────────────────────────────────────────

class StaffTasks(TaskSet):
    access_token: str | None = None

    def on_start(self):
        resp = self.client.post("/api/v1/auth/login", json=STAFF_CREDENTIALS)
        if resp.status_code == 200:
            self.access_token = resp.json().get("access_token")

    def _auth_header(self) -> dict:
        return {"Authorization": f"Bearer {self.access_token}"} if self.access_token else {}

    @task(3)
    def view_live_queue(self):
        if DEMO_HOSPITAL_ID:
            self.client.get(
                f"/api/v1/queues/hospitals/{DEMO_HOSPITAL_ID}/live",
                headers=self._auth_header(),
                name="/api/v1/queues/hospitals/[id]/live",
            )

    @task(1)
    def register_walkin(self):
        if not DEMO_HOSPITAL_ID or not DEMO_DEPT_ID or not self.access_token:
            return
        self.client.post(
            "/api/v1/patients/walk-in",
            json={
                "full_name": "Walk-in Patient",
                "phone": random_phone(),
                "hospital_id": DEMO_HOSPITAL_ID,
                "department_id": DEMO_DEPT_ID,
                "visit_reason": "Walk-in consultation",
            },
            headers=self._auth_header(),
            name="/api/v1/patients/walk-in",
        )


# ── Public Display Task ─────────────────────────────────────

class PublicDisplayTasks(TaskSet):
    @task(1)
    def public_display(self):
        if DEMO_DEPT_ID:
            self.client.get(
                f"/api/v1/queues/display/{DEMO_DEPT_ID}",
                name="/api/v1/queues/display/[id] (public)",
            )


# ── User classes ────────────────────────────────────────────

class PatientQueueUser(HttpUser):
    tasks = [PatientTasks]
    wait_time = between(1, 5)
    weight = 10


class DoctorConsultUser(HttpUser):
    tasks = [DoctorTasks]
    wait_time = between(3, 10)
    weight = 2


class StaffReceptionUser(HttpUser):
    tasks = [StaffTasks]
    wait_time = between(2, 8)
    weight = 3


class PublicDisplayUser(HttpUser):
    tasks = [PublicDisplayTasks]
    wait_time = between(5, 15)
    weight = 5


# ── Discover IDs on startup ─────────────────────────────────

@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    global DEMO_HOSPITAL_ID, DEMO_DEPT_ID
    import requests
    base = environment.host
    try:
        resp = requests.get(f"{base}/api/v1/hospitals/nearby?lat=13.0827&lon=80.2707&radius_km=20", timeout=10)
        if resp.status_code == 200:
            hospitals = resp.json().get("hospitals", [])
            onboarded = [h for h in hospitals if h.get("listing_status") == "ONBOARDED"]
            if onboarded:
                DEMO_HOSPITAL_ID = onboarded[0]["id"]
                # Get departments
                dept_resp = requests.get(f"{base}/api/v1/departments?hospital_id={DEMO_HOSPITAL_ID}", timeout=10)
                if dept_resp.status_code == 200:
                    depts = dept_resp.json().get("departments", [])
                    if depts:
                        DEMO_DEPT_ID = depts[0]["id"]
        print(f"[locust] Resolved hospital={DEMO_HOSPITAL_ID} dept={DEMO_DEPT_ID}")
    except Exception as exc:
        print(f"[locust] Could not resolve demo IDs: {exc}")
