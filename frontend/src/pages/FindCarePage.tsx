import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  Clock,
  ExternalLink,
  LocateFixed,
  MapPin,
  Phone,
  RefreshCw,
  Search,
  Star,
  Users,
  X,
} from "lucide-react";
import { api, formatApiError } from "../services/api";
import { HospitalMap } from "../components/HospitalMap";
import type { HospitalCard } from "../types";

const CHENNAI_CENTER = { lat: 13.0827, lon: 80.2707 };

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------
interface GooglePlace {
  place_id: string;
  name: string;
  formatted_address: string | null;
  locality: string | null;
  latitude: number | null;
  longitude: number | null;
  types: string[];
  rating: number | null;
  user_ratings_total: number | null;
  is_open_now: boolean | null;
  phone: string | null;
  website: string | null;
  google_maps_url: string | null;
  distance_km: number | null;
  distance_label: string | null;
  business_status: string;
  carequeue_hospital_id: string | null;
  carequeue_onboarding_state: string | null;
  carequeue_slug: string | null;
  live_queue_enabled: boolean;
  status_message?: string;
  source: "google_places";
}

interface PlacesResponse {
  source: "google_places";
  count: number;
  places: GooglePlace[];
  hint?: string;
  attribution?: string;
}

// ---------------------------------------------------------------------------
// Helper: render star rating
// ---------------------------------------------------------------------------
function StarRating({ rating, count }: { rating: number | null; count: number | null }) {
  if (rating == null) return null;
  return (
    <span className="inline-flex items-center gap-0.5 text-xs text-amber-600">
      <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden="true" />
      <span className="font-semibold tabular-nums">{rating.toFixed(1)}</span>
      {count != null && <span className="text-slate-soft">({count.toLocaleString()})</span>}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Google Place card (not CareQueue-integrated)
// ---------------------------------------------------------------------------
function GooglePlaceCard({
  place,
  isSelected,
  onSelect,
}: {
  place: GooglePlace;
  isSelected: boolean;
  onSelect: () => void;
}) {
  return (
    <article
      onClick={onSelect}
      className={`card-3d-interactive cursor-pointer rounded-2xl p-4 ${
        isSelected ? "!border-terracotta ring-2 ring-terracotta/30" : ""
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-blue-700">
              Google Maps
            </span>
            {place.is_open_now === true && (
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                Open now
              </span>
            )}
            {place.is_open_now === false && (
              <span className="rounded-full bg-red-50 px-2 py-0.5 text-[10px] font-semibold text-red-700">
                Closed
              </span>
            )}
          </div>
          <h2 className="mt-1.5 truncate text-base font-bold text-slate">{place.name}</h2>
          {(place.locality || place.formatted_address) && (
            <p className="mt-0.5 flex items-start gap-1 text-xs text-slate-soft">
              <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span className="line-clamp-2">
                {place.locality || place.formatted_address}
              </span>
            </p>
          )}
          <div className="mt-1.5">
            <StarRating rating={place.rating} count={place.user_ratings_total} />
          </div>
        </div>
        {place.distance_label && (
          <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-soft">
            {place.distance_label}
          </span>
        )}
      </div>

      {/* Queue integration status */}
      <div className="mt-3 rounded-md bg-chalk px-3 py-2 text-xs text-slate-soft">
        {place.live_queue_enabled ? (
          <span className="font-semibold text-terracotta">✓ CareQueue live queue available</span>
        ) : (
          <span>Queue integration unavailable at this facility</span>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2.5">
        {place.live_queue_enabled && place.carequeue_hospital_id ? (
          <Link
            to={`/hospitals/${place.carequeue_hospital_id}`}
            className="inline-flex min-h-[40px] items-center rounded-full bg-terracotta px-4 text-xs font-semibold text-white hover:bg-terracotta-hover"
          >
            View live queue &amp; get token
          </Link>
        ) : null}
        {place.google_maps_url && (
          <a
            href={place.google_maps_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex min-h-[40px] items-center gap-1 rounded-full border border-stone/60 px-3 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Google Maps</span>
          </a>
        )}
        {place.phone && (
          <a
            href={`tel:${place.phone}`}
            className="inline-flex min-h-[40px] items-center gap-1 rounded-full border border-stone/60 px-3 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            <Phone className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{place.phone}</span>
          </a>
        )}
      </div>
    </article>
  );
}

// ---------------------------------------------------------------------------
// CareQueue hospital card (from local DB)
// ---------------------------------------------------------------------------
function CareQueueHospitalCard({
  h,
  isSelected,
  onSelect,
}: {
  h: HospitalCard;
  isSelected: boolean;
  onSelect: () => void;
}) {
  const { t } = useTranslation();
  return (
    <article
      onClick={onSelect}
      className={`card-3d-interactive cursor-pointer rounded-2xl p-4 ${
        isSelected ? "!border-terracotta ring-2 ring-terracotta/30" : ""
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
                h.live_queue_enabled ? "bg-terracotta-tint text-slate" : "bg-chalk-deep text-slate-soft"
              }`}
            >
              {h.live_queue_enabled ? "Live Queue Active" : h.onboarding_state}
            </span>
            <span className="text-xs capitalize text-slate-soft">{h.facility_type}</span>
            {h.verification_status === "verified" && (
              <span className="rounded-full border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-900">
                Verified
              </span>
            )}
            {(h.is_demo || h.queue_is_simulated) && (
              <span className="rounded-full border border-amber-400/70 bg-amber-50 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-900">
                {h.verification_status === "verified" ? "SIMULATED QUEUE" : "DEMO DATA"}
              </span>
            )}
          </div>
          <h2 className="mt-1.5 text-base font-bold text-slate">{h.name}</h2>
          {(h.locality || h.address_text) && (
            <p className="mt-0.5 flex items-start gap-1 text-xs text-slate-soft">
              <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                {h.locality}
                {h.pincode ? ` · ${h.pincode}` : ""}
                {h.address_text ? ` — ${h.address_text}` : ""}
              </span>
            </p>
          )}
        </div>
        {h.distance_label && (
          <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-soft">
            {h.distance_label}
          </span>
        )}
      </div>

      {h.live_queue_enabled && h.estimated_wait_minutes != null && (
        <div className="inset-well mt-3 grid grid-cols-3 gap-2 rounded-xl px-3 py-2 text-xs">
          <div className="flex items-center gap-1.5 text-slate">
            <Clock className="h-3.5 w-3.5 text-terracotta" aria-hidden="true" />
            <span className="font-semibold tabular-nums">~{h.estimated_wait_minutes} min</span>
          </div>
          <div className="flex items-center gap-1.5 text-slate">
            <Users className="h-3.5 w-3.5 text-slate-soft" aria-hidden="true" />
            <span className="tabular-nums">{h.current_queue_length ?? 0} waiting</span>
          </div>
          <div className="text-right text-slate-soft tabular-nums">
            {h.avg_consultation_minutes ? `${h.avg_consultation_minutes}m avg` : ""}
          </div>
        </div>
      )}

      {h.opening_hours_raw && (
        <p className="mt-2 text-xs text-slate-soft">Hours: {h.opening_hours_raw}</p>
      )}

      {!h.live_queue_enabled && (
        <p className="mt-2 rounded-md bg-chalk px-3 py-1.5 text-xs text-slate-soft">
          {t("location.discoveredNotice")}
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2.5">
        <Link
          to={`/hospitals/${h.id}`}
          className={`inline-flex min-h-[40px] items-center rounded-full px-4 text-xs font-semibold ${
            h.live_queue_enabled
              ? "btn-3d text-white"
              : "btn-3d-secondary text-slate"
          }`}
        >
          {h.live_queue_enabled ? "View live queue & get token" : "Details & actions"}
        </Link>
        {h.phone && (
          <a
            href={`tel:${h.phone}`}
            className="inline-flex min-h-[40px] items-center gap-1 rounded-full border border-stone/60 px-3 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            <Phone className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{h.phone}</span>
          </a>
        )}
      </div>
    </article>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------
export const FindCarePage: React.FC = () => {
  const { t } = useTranslation();
  const [coords, setCoords] = useState<{ lat: number; lon: number } | null>(null);
  const [geoStatus, setGeoStatus] = useState<"idle" | "requesting" | "granted" | "denied">("idle");
  const [locality, setLocality] = useState("");
  const [facilityType, setFacilityType] = useState<"" | "hospital" | "clinic">("");
  const [onboardedOnly, setOnboardedOnly] = useState(false);
  const [placeQuery, setPlaceQuery] = useState("");
  const [searchFilter, setSearchFilter] = useState("");
  const [placeResults, setPlaceResults] = useState<Array<{ display_name: string; lat: number; lon: number }>>([]);
  const [searchingPlace, setSearchingPlace] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Tab: "carequeue" (local DB) | "discover" (Google Places)
  const [activeTab, setActiveTab] = useState<"carequeue" | "discover">("carequeue");
  const [discoverRadius, setDiscoverRadius] = useState<5 | 10>(5);
  const [discoverType, setDiscoverType] = useState<"hospital" | "doctor" | "pharmacy">("hospital");
  const [selectedPlaceId, setSelectedPlaceId] = useState<string | null>(null);

  const localitiesQuery = useQuery({
    queryKey: ["localities"],
    queryFn: async () =>
      (await api.get("/hospitals/localities")).data as { localities: string[]; pincodes: string[] },
  });

  const nearbyQuery = useQuery({
    queryKey: ["nearby-hospitals", coords, locality, facilityType, onboardedOnly, searchFilter],
    queryFn: async () => {
      const params: Record<string, string | number | boolean> = { radius_km: 25 };
      if (coords) {
        params.lat = coords.lat;
        params.lon = coords.lon;
      }
      if (locality) params.locality = locality;
      if (facilityType) params.type = facilityType;
      if (onboardedOnly) params.onboarded = true;
      if (searchFilter.trim()) params.q = searchFilter.trim();
      const { data } = await api.get("/hospitals/nearby", { params });
      return data as { hospitals: HospitalCard[]; count: number; empty_hint?: string | null };
    },
    refetchInterval: 20000,
    enabled: activeTab === "carequeue",
  });

  const placesQuery = useQuery({
    queryKey: ["google-places-nearby", coords, discoverRadius, discoverType],
    queryFn: async () => {
      if (!coords) return { count: 0, places: [] as GooglePlace[], hint: "Use My Current Location first to discover real nearby facilities." } as PlacesResponse;
      const { data } = await api.get("/places/nearby", {
        params: { lat: coords.lat, lon: coords.lon, radius_km: discoverRadius, place_type: discoverType },
      });
      return data as PlacesResponse;
    },
    enabled: activeTab === "discover",
    refetchInterval: false,
    staleTime: 5 * 60 * 1000, // 5 minutes
  });

  const requestLocation = () => {
    if (!navigator.geolocation) {
      setGeoStatus("denied");
      return;
    }
    setGeoStatus("requesting");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        setGeoStatus("granted");
      },
      () => {
        setGeoStatus("denied");
      },
      { enableHighAccuracy: false, timeout: 8000 }
    );
  };

  const handlePlaceSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = placeQuery.trim();
    setSearchFilter(trimmed);
    if (trimmed.length < 2) {
      setPlaceResults([]);
      return;
    }
    try {
      setSearchingPlace(true);
      const { data } = await api.get("/hospitals/search", { params: { q: `${trimmed} Chennai` } });
      setPlaceResults(data.results || []);
    } catch {
      setPlaceResults([]);
    } finally {
      setSearchingPlace(false);
    }
  };

  const resetFilters = () => {
    setCoords(null);
    setGeoStatus("idle");
    setLocality("");
    setFacilityType("");
    setOnboardedOnly(false);
    setPlaceQuery("");
    setSearchFilter("");
    setPlaceResults([]);
  };

  const hospitals = nearbyQuery.data?.hospitals || [];
  const hasDemoFacilities = hospitals.some((h) => h.is_demo);
  const places = placesQuery.data?.places || [];

  // Build a combined hospital list for the map (for Discover tab, convert places that have lat/lon)
  const mapHospitals: HospitalCard[] = activeTab === "carequeue"
    ? hospitals
    : places
        .filter((p) => p.latitude != null && p.longitude != null)
        .map((p) => ({
          id: p.place_id,
          name: p.name,
          name_ta: null,
          slug: p.carequeue_slug || p.place_id,
          facility_type: "hospital",
          onboarding_state: (p.carequeue_onboarding_state as "DISCOVERED" | "CLAIMED" | "ONBOARDED") || "DISCOVERED",
          live_queue_enabled: p.live_queue_enabled,
          status_message: p.status_message || null,
          latitude: p.latitude,
          longitude: p.longitude,
          distance_km: p.distance_km,
          distance_label: p.distance_label,
          address_text: p.formatted_address,
          locality: p.locality,
          pincode: null,
          phone: p.phone,
          website: p.website,
          opening_hours_raw: null,
          emergency_tag: null,
          operator_type: null,
          specialties: p.types,
          data_source: "google_places",
          verification_status: "unverified",
          is_demo: false,
          queue_is_simulated: false,
        }));

  const mapSelectedId = activeTab === "discover" ? selectedPlaceId : selectedId;
  const mapOnSelect = activeTab === "discover"
    ? (id: string) => setSelectedPlaceId(id)
    : (id: string) => setSelectedId(id);

  return (
    <div className="space-y-6">
      {/* Location & filter header */}
      <section className="card-3d rounded-2xl p-5 sm:p-6">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
          <div>
            <h1 className="text-2xl font-bold text-slate">{t("location.explainerTitle")}</h1>
            <p className="mt-1 text-sm text-slate-soft">{t("location.explainerBody")}</p>
          </div>
          <button
            type="button"
            onClick={requestLocation}
            className="btn-3d inline-flex min-h-[44px] shrink-0 items-center justify-center gap-2 rounded-full px-6 py-2.5 text-sm font-semibold text-white"
          >
            <LocateFixed className="h-4 w-4" aria-hidden="true" />
            <span>{geoStatus === "requesting" ? "Locating…" : t("location.useMyLocation")}</span>
          </button>
        </div>

        {geoStatus === "granted" && coords && (
          <div className="mt-3 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
            📍 Location detected: {coords.lat.toFixed(4)}°N, {coords.lon.toFixed(4)}°E
          </div>
        )}

        {geoStatus === "denied" && (
          <div className="mt-4 rounded-md border border-warning/40 bg-chalk p-3 text-sm text-warning">
            Location access was declined or unavailable. Choose a Chennai locality or search an area below.
          </div>
        )}

        {/* CareQueue filters (only shown in carequeue tab) */}
        {activeTab === "carequeue" && (
          <div className="mt-5 grid gap-3 md:grid-cols-4">
            <div>
              <label htmlFor="locality-select" className="block text-xs font-semibold text-slate-soft">
                {t("location.orChooseArea")}
              </label>
              <select
                id="locality-select"
                value={locality}
                onChange={(e) => setLocality(e.target.value)}
                className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
              >
                <option value="">{t("location.allLocalities")}</option>
                {(localitiesQuery.data?.localities || []).map((loc) => (
                  <option key={loc} value={loc}>
                    {loc}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="type-select" className="block text-xs font-semibold text-slate-soft">
                Facility type
              </label>
              <select
                id="type-select"
                value={facilityType}
                onChange={(e) => setFacilityType(e.target.value as "" | "hospital" | "clinic")}
                className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
              >
                <option value="">{t("location.allTypes")}</option>
                <option value="hospital">{t("location.hospitalsOnly")}</option>
                <option value="clinic">{t("location.clinicsOnly")}</option>
              </select>
            </div>

            <div className="flex items-end">
              <label className="flex min-h-[44px] w-full cursor-pointer items-center gap-2 rounded-md border border-stone/60 bg-chalk px-3 text-sm font-medium text-slate">
                <input
                  type="checkbox"
                  checked={onboardedOnly}
                  onChange={(e) => setOnboardedOnly(e.target.checked)}
                  className="h-4 w-4 accent-terracotta"
                />
                <span>{t("location.onboardedOnly")}</span>
              </label>
            </div>

            <form onSubmit={handlePlaceSearch} className="flex items-end gap-2">
              <div className="relative flex-1">
                <label htmlFor="place-search" className="block text-xs font-semibold text-slate-soft">
                  Area or address search
                </label>
                <input
                  id="place-search"
                  type="text"
                  value={placeQuery}
                  onChange={(e) => {
                    const val = e.target.value;
                    setPlaceQuery(val);
                    setSearchFilter(val);
                  }}
                  placeholder={t("location.searchPlaceholder")}
                  className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 pr-8 text-sm text-slate"
                />
                {placeQuery && (
                  <button
                    type="button"
                    onClick={() => {
                      setPlaceQuery("");
                      setSearchFilter("");
                      setPlaceResults([]);
                    }}
                    aria-label="Clear search"
                    className="absolute bottom-2.5 right-2 text-slate-soft hover:text-slate"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>
              <button
                type="submit"
                disabled={searchingPlace}
                className="inline-flex min-h-[44px] items-center gap-1 rounded-md border border-slate px-3.5 text-sm font-semibold text-slate hover:bg-chalk-deep disabled:opacity-60"
              >
                <Search className="h-4 w-4" aria-hidden="true" />
                <span>{searchingPlace ? "Searching…" : t("location.searchBtn")}</span>
              </button>
            </form>
          </div>
        )}

        {/* Google Places / Discover controls */}
        {activeTab === "discover" && (
          <div className="mt-5 flex flex-wrap gap-3">
            <div>
              <label htmlFor="radius-select" className="block text-xs font-semibold text-slate-soft">
                Search radius
              </label>
              <select
                id="radius-select"
                value={discoverRadius}
                onChange={(e) => setDiscoverRadius(Number(e.target.value) as 5 | 10)}
                className="mt-1 min-h-[44px] rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
              >
                <option value={5}>5 km</option>
                <option value={10}>10 km</option>
              </select>
            </div>
            <div>
              <label htmlFor="discover-type" className="block text-xs font-semibold text-slate-soft">
                Place type
              </label>
              <select
                id="discover-type"
                value={discoverType}
                onChange={(e) => setDiscoverType(e.target.value as "hospital" | "doctor" | "pharmacy")}
                className="mt-1 min-h-[44px] rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
              >
                <option value="hospital">Hospitals &amp; Clinics</option>
                <option value="doctor">Doctors</option>
                <option value="pharmacy">Pharmacies</option>
              </select>
            </div>
            {!coords && (
              <div className="flex items-end">
                <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                  Click <strong>"Use My Current Location"</strong> above to discover real nearby facilities.
                </p>
              </div>
            )}
            {coords && (
              <div className="flex items-end">
                <button
                  type="button"
                  onClick={() => void placesQuery.refetch()}
                  disabled={placesQuery.isFetching}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep disabled:opacity-60"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${placesQuery.isFetching ? "animate-spin" : ""}`} />
                  <span>{placesQuery.isFetching ? "Searching…" : "Search again"}</span>
                </button>
              </div>
            )}
          </div>
        )}

        {placeResults.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {placeResults.map((r) => (
              <button
                key={r.display_name}
                type="button"
                onClick={() => {
                  setCoords({ lat: r.lat, lon: r.lon });
                  setPlaceResults([]);
                }}
                className="rounded-full border border-stone/60 bg-chalk px-3 py-1 text-xs text-slate hover:bg-chalk-deep"
              >
                {r.display_name}
              </button>
            ))}
          </div>
        )}
      </section>

      {/* Demo data notice */}
      {activeTab === "carequeue" && hasDemoFacilities && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-300/60 bg-amber-50/70 px-4 py-2.5 text-xs text-slate">
          <span>
            <strong className="font-semibold">DEMO DATA:</strong> Synthetic Chennai demo facilities and simulated live queue metrics are active for development testing.
          </span>
          <span className="tabular-nums text-slate-soft">{hospitals.length} facilities shown</span>
        </div>
      )}

      {/* Tab switcher */}
      <div className="inset-well flex gap-1.5 rounded-2xl p-1.5">
        <button
          type="button"
          onClick={() => setActiveTab("carequeue")}
          className={`flex-1 rounded-xl px-4 py-2.5 text-sm font-semibold transition ${
            activeTab === "carequeue"
              ? "bg-surface text-slate shadow-[0_4px_12px_-3px_rgba(46,52,64,0.16),inset_0_1px_0_#fff]"
              : "text-slate-soft hover:text-slate"
          }`}
        >
          CareQueue Directory
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("discover")}
          className={`flex-1 rounded-xl px-4 py-2.5 text-sm font-semibold transition ${
            activeTab === "discover"
              ? "bg-surface text-slate shadow-[0_4px_12px_-3px_rgba(46,52,64,0.16),inset_0_1px_0_#fff]"
              : "text-slate-soft hover:text-slate"
          }`}
        >
          Discover Nearby (Google Maps)
        </button>
      </div>

      {/* Main content */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-5">
          {/* CareQueue tab */}
          {activeTab === "carequeue" && (
            <>
              {nearbyQuery.isLoading && (
                <div className="rounded-lg border border-stone/40 bg-surface p-6 text-sm text-slate-soft">
                  Loading Chennai facilities…
                </div>
              )}
              {nearbyQuery.isError && (
                <div className="rounded-lg border border-priority/40 bg-surface p-6 text-sm text-priority">
                  <p className="font-semibold">Could not load nearby hospitals.</p>
                  <p className="mt-1 text-xs text-slate-soft">
                    {formatApiError(nearbyQuery.error, "Please verify the backend API is running and try again.")}
                  </p>
                  <button
                    type="button"
                    onClick={() => nearbyQuery.refetch()}
                    className="mt-3 inline-flex min-h-[38px] items-center gap-1.5 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Retry</span>
                  </button>
                </div>
              )}
              {!nearbyQuery.isLoading && !nearbyQuery.isError && hospitals.length === 0 && (
                <div className="rounded-lg border border-stone/40 bg-surface p-6 text-sm text-slate-soft">
                  <p>{nearbyQuery.data?.empty_hint || "No hospitals matched your filters."}</p>
                  <button
                    type="button"
                    onClick={resetFilters}
                    className="mt-3 inline-flex min-h-[38px] items-center rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
                  >
                    Reset filters
                  </button>
                </div>
              )}
              {hospitals.map((h) => (
                <CareQueueHospitalCard
                  key={h.id}
                  h={h}
                  isSelected={selectedId === h.id}
                  onSelect={() => setSelectedId(h.id)}
                />
              ))}
            </>
          )}

          {/* Discover tab */}
          {activeTab === "discover" && (
            <>
              {!coords && (
                <div className="rounded-lg border border-blue-200 bg-blue-50 p-6 text-sm text-blue-800">
                  <p className="font-semibold">Use your current location to discover real nearby facilities.</p>
                  <p className="mt-1 text-xs">
                    Click <strong>"Use My Current Location"</strong> above, then Google Maps will search for hospitals
                    and clinics within {discoverRadius} km.
                  </p>
                </div>
              )}
              {coords && placesQuery.isLoading && (
                <div className="rounded-lg border border-stone/40 bg-surface p-6 text-sm text-slate-soft">
                  Searching Google Maps for nearby facilities…
                </div>
              )}
              {coords && placesQuery.isError && (
                <div className="rounded-lg border border-priority/40 bg-surface p-6 text-sm text-priority">
                  <p className="font-semibold">Could not load Google Places results.</p>
                  <p className="mt-1 text-xs text-slate-soft">
                    {formatApiError(placesQuery.error, "Check the backend GOOGLE_MAPS_API_KEY configuration.")}
                  </p>
                  <button
                    type="button"
                    onClick={() => placesQuery.refetch()}
                    className="mt-3 inline-flex min-h-[38px] items-center gap-1.5 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Retry</span>
                  </button>
                </div>
              )}
              {coords && !placesQuery.isLoading && placesQuery.data && (
                <>
                  {placesQuery.data.hint && (
                    <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
                      {placesQuery.data.hint}
                    </div>
                  )}
                  {placesQuery.data.count === 0 && !placesQuery.data.hint && (
                    <div className="rounded-lg border border-stone/40 bg-surface p-6 text-sm text-slate-soft">
                      No facilities found within {discoverRadius} km. Try increasing the radius or changing the place type.
                    </div>
                  )}
                  {places.map((p) => (
                    <GooglePlaceCard
                      key={p.place_id}
                      place={p}
                      isSelected={selectedPlaceId === p.place_id}
                      onSelect={() => setSelectedPlaceId(p.place_id)}
                    />
                  ))}
                  {placesQuery.data.attribution && (
                    <p className="text-right text-xs text-slate-soft">{placesQuery.data.attribution}</p>
                  )}
                </>
              )}
            </>
          )}
        </div>

        <div className="lg:col-span-7">
          <div className="sticky top-24">
            <HospitalMap
              hospitals={mapHospitals}
              center={coords || CHENNAI_CENTER}
              userLocation={coords}
              selectedId={mapSelectedId}
              onSelect={mapOnSelect}
            />
          </div>
        </div>
      </div>
    </div>
  );
};
