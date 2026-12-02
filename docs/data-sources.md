# CareQueue Data Sources & Attribution

Last verified: 2026-11-28

## 1. Hospital & Clinic Directory (Chennai)
- **Source:** OpenStreetMap via the Overpass API (`https://overpass-api.de/api/interpreter`).
- **License:** Open Database License (ODbL). Attribution `"© OpenStreetMap contributors"` is displayed on every map and hospital directory view.
- **Usage Policy:** Never called from user requests. Synchronized via a scheduled weekly ETL (and manual Super Admin trigger) with descriptive `User-Agent` and contact email from `OSM_CONTACT_EMAIL`. Backoff on HTTP 429/504 using `Retry-After`. Raw snapshots are archived for reproducibility.
- **Honesty Policy:** Directory entries start as `DISCOVERED`. Live queue tokens and wait estimates are enabled **only** for `ONBOARDED` hospitals.

## 2. Place / Address Search (Fallback)
- **Source:** Nominatim (`https://nominatim.openstreetmap.org/search`).
- **Constraints:** Max 1 request/second across the entire application (enforced via global Redis token bucket), explicit-submit only (never autocomplete), results cached in Redis with long TTL, custom `User-Agent`. Primary area selection uses locally imported `locality`/`pincode` lists from PostgreSQL.

## 3. Map Tiles
- **Source:** OpenFreeMap vector tiles (`https://tiles.openfreemap.org/styles/positron`) rendered with MapLibre GL JS, restyled to Slate & Terracotta.
- **Constraints:** Best-effort public service; style URL is configurable via `VITE_MAP_STYLE_URL`. If tiles fail to load, the UI gracefully degrades to the synced hospital list view.

## 4. Travel Time / Routing (Optional)
- **Source:** Straight-line distance (`ST_Distance` via PostGIS) is the default ("≈ X.X km away (straight line)"). Optional road ETA on explicit user click uses a configurable OSRM endpoint behind a global 1 req/s Redis rate limiter + cache + circuit breaker.

## 5. Notifications
- **Default Free Channels:** In-app (WebSocket + PostgreSQL), Web Push (VAPID), Email (SMTP / Resend / Brevo configurable; mock logger in dev).
- **SMS (Optional):** Disabled by default (`SMS_ENABLED=false`). In India, commercial SMS requires TRAI DLT registration and paid credits; configuration hooks are documented without fake credentials.
