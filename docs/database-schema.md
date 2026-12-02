# CareQueue Database Schema & ER Diagram

## 1. Engine & Extensions
- **Database:** PostgreSQL 16
- **Spatial Extension:** PostGIS (`geography(Point, 4326)` with GiST index for accurate Earth-surface distance queries via `ST_DWithin` and `ST_Distance`).
- **Migrations:** Managed by Alembic (`backend/migrations/`).

---

## 2. Entity Relationship Diagram

```mermaid
erDiagram
    hospitals ||--o{ departments : "has"
    hospitals ||--o{ users : "scopes (nullable for SuperAdmin/Patient)"
    hospitals ||--o{ queue_tokens : "tenant"
    hospitals ||--o{ hospital_join_requests : "receives"
    users }o--|| roles : "assigned"
    roles ||--o{ role_permissions : "grants"
    permissions ||--o{ role_permissions : "granted_by"
    users ||--o| patients : "profile"
    users ||--o| doctors : "profile"
    doctors }o--o{ departments : "doctor_departments"
    departments ||--o{ appointments : "schedules"
    patients ||--o{ appointments : "books"
    departments ||--o{ queue_tokens : "manages"
    patients ||--o{ queue_tokens : "holds"
    doctors ||--o{ queue_tokens : "serves"
    queue_tokens ||--o{ queue_events : "records"
    queue_tokens ||--o| consultations : "results_in"
    queue_tokens ||--o{ emergency_overrides : "escalated_by"
    queue_tokens ||--o{ prediction_records : "estimated_by"
    users ||--o{ notifications : "receives"
    users ||--o{ audit_logs : "performs"
```

---

## 3. Table Specifications

### Identity & RBAC
- `roles`: `id`, `name` (`super_admin`, `hospital_admin`, `doctor`, `receptionist`, `patient`), `description`, timestamps.
- `permissions`: `id`, `code` (e.g., `queue:override_emergency`, `etl:trigger`), `description`.
- `role_permissions`: `role_id` (FK), `permission_id` (FK), composite PK.
- `users`: `id` (UUID PK), `email` (unique, indexed), `phone` (nullable, indexed), `password_hash` (Argon2id), `full_name`, `role_id` (FK), `hospital_id` (FK nullable, tenant scope for staff), `preferred_language` (`en` | `ta`), `consent_accepted_at`, `is_active`, `deleted_at` (soft delete), timestamps.

### Directory, Multi-Tenancy & Chennai Discovery
- `hospitals`:
  - `id` (UUID PK), `name`, `name_ta` (nullable), `slug` (unique), `region_id` (indexed), `osm_type` (nullable), `osm_id` (nullable), `facility_type` (`hospital` | `clinic`), `onboarding_state` (`DISCOVERED` | `CLAIMED` | `ONBOARDED`, indexed).
  - `location` (`geography(Point, 4326)`, GiST index), `address_text`, `locality` (indexed), `pincode` (indexed), `phone`, `website`, `opening_hours_raw`, `emergency_tag`, `operator_name`, `operator_type`, `specialties` (JSONB), `raw_tags` (JSONB).
  - `queue_policies` (JSONB: max tokens/day, allow self-cancel, operating mode), `source_missing_at`, `consecutive_misses`, `last_synced_at`, `is_active`, `deleted_at`, timestamps.
  - Unique constraint: `(osm_type, osm_id)` where both are non-null.
- `hospital_join_requests`: `id`, `hospital_id` (FK), `requester_user_id` (FK nullable), `ip_hash`, `note`, `created_at`. Unique `(hospital_id, requester_user_id)` when user present.
- `etl_runs`: `id`, `source` (`overpass`), `region_id`, `started_at`, `finished_at`, `status` (`RUNNING` | `SUCCESS` | `FAILED`), `counts` (JSONB), `snapshot_ref`, `error`.

### Departments, Doctors & Patients
- `departments`: `id`, `hospital_id` (FK), `name`, `name_ta`, `code`, `operating_hours` (JSONB), `avg_consultation_minutes` (float), `max_concurrent_doctors` (int), `is_active`, `deleted_at`, timestamps. Unique `(hospital_id, code)`.
- `doctors`: `id`, `user_id` (FK unique), `hospital_id` (FK), `registration_number`, `specialization`, `is_available` (bool), `availability_status` (`AVAILABLE` | `IN_CONSULTATION` | `ON_BREAK` | `UNAVAILABLE`), `status_reason`, `avg_consultation_minutes`, `deleted_at`, timestamps.
- `doctor_departments`: `doctor_id` (FK), `department_id` (FK), `is_primary`, composite PK.
- `patients`: `id`, `user_id` (FK nullable for walk-ins), `hospital_id` (FK nullable for cross-hospital patients), `patient_code` (unique non-identifying display ref), `full_name`, `phone`, `date_of_birth` (nullable), `preferred_language`, `deleted_at`, timestamps.

### Queue Operations & Intelligence
- `appointments`: `id`, `hospital_id`, `department_id`, `patient_id`, `doctor_id`, `scheduled_for`, `status`, `visit_reference`, timestamps.
- `queue_tokens`:
  - `id` (UUID PK), `hospital_id` (FK, indexed), `department_id` (FK, indexed), `patient_id` (FK), `doctor_id` (FK nullable), `appointment_id` (FK nullable).
  - `token_date` (DATE, indexed), `sequence_number` (INT), `token_number` (VARCHAR e.g. `GEN-014`).
  - `status` (`WAITING`, `CALLED`, `IN_CONSULTATION`, `COMPLETED`, `CANCELLED`, `NO_SHOW`, indexed).
  - `priority_level` (`NORMAL` | `EMERGENCY`, default `NORMAL`), `priority_rank` (INT: 0 normal, 100 emergency).
  - `estimated_wait_minutes` (FLOAT nullable), `estimated_wait_min` (FLOAT nullable), `estimated_wait_max` (FLOAT nullable), `prediction_method` (`ml` | `baseline`), `last_predicted_at`.
  - `checked_in_at`, `called_at`, `started_at`, `completed_at`, `cancelled_at`, `created_at`, `updated_at`.
  - Unique constraint: `(hospital_id, department_id, token_date, sequence_number)`.
  - Partial/composite index on `(hospital_id, department_id, status, priority_rank DESC, sequence_number ASC)`.
- `queue_events`: `id`, `token_id` (FK), `hospital_id`, `event_type`, `from_status`, `to_status`, `actor_user_id` (FK nullable), `metadata` (JSONB), `created_at`.
- `consultations`: `id`, `token_id` (FK unique), `hospital_id`, `department_id`, `doctor_id`, `patient_id`, `started_at`, `ended_at`, `duration_minutes` (float), `notes_ref` (minimal non-clinical ref), timestamps.
- `emergency_overrides`: `id`, `token_id` (FK), `hospital_id`, `department_id`, `staff_user_id` (FK NOT NULL), `reason` (TEXT NOT NULL), `previous_position`, `new_position`, `created_at`.
- `prediction_records`: `id`, `token_id` (FK nullable), `hospital_id`, `department_id`, `features` (JSONB), `predicted_wait_minutes`, `wait_min`, `wait_max`, `model_name`, `model_version`, `actual_wait_minutes` (nullable, filled on consultation start), `created_at`.
- `notifications`: `id`, `user_id` (FK), `hospital_id` (nullable), `token_id` (nullable), `channel` (`in_app` | `web_push` | `email` | `sms`), `title`, `body`, `status` (`PENDING` | `SENT` | `FAILED` | `READ`), `metadata` (JSONB), `created_at`, `sent_at`.
- `audit_logs`: `id`, `hospital_id` (nullable), `actor_user_id` (FK nullable), `action`, `resource_type`, `resource_id`, `reason`, `ip_hash`, `correlation_id`, `details` (JSONB), `created_at`.
