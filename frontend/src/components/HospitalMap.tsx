/**
 * HospitalMap – interactive map component for CareQueue.
 *
 * Rendering strategy (in priority order):
 * 1. Google Maps JavaScript API – used when VITE_GOOGLE_MAPS_API_KEY is set
 *    OR when the backend /api/v1/config/maps returns a browser key.
 *    Provides richer InfoWindows, Street View, and official styling.
 * 2. MapLibre GL + OpenFreeMap tiles (free, attribution-only) – fallback when
 *    no Google Maps key is available. Zero cost, no API key required.
 *
 * The component is intentionally self-contained: it manages its own Google Maps
 * script loading so other pages need not think about it.
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import type { HospitalCard } from "../types";

interface HospitalMapProps {
  hospitals: HospitalCard[];
  center: { lat: number; lon: number };
  userLocation: { lat: number; lon: number } | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

// ---------------------------------------------------------------------------
// Google Maps loader (singleton)
// ---------------------------------------------------------------------------

let _googleMapsPromise: Promise<void> | null = null;

function loadGoogleMapsScript(apiKey: string): Promise<void> {
  if (_googleMapsPromise) return _googleMapsPromise;
  if (typeof window !== "undefined" && window.google?.maps) {
    _googleMapsPromise = Promise.resolve();
    return _googleMapsPromise;
  }
  _googleMapsPromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&libraries=places&loading=async`;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => {
      _googleMapsPromise = null;
      reject(new Error("Failed to load Google Maps script."));
    };
    document.head.appendChild(script);
  });
  return _googleMapsPromise;
}

// ---------------------------------------------------------------------------
// Google Maps implementation
// ---------------------------------------------------------------------------

function GoogleMapsView({
  hospitals,
  center,
  userLocation,
  selectedId,
  onSelect,
}: HospitalMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<google.maps.Map | null>(null);
  const markersRef = useRef<google.maps.Marker[]>([]);
  const infoWindowRef = useRef<google.maps.InfoWindow | null>(null);
  const userMarkerRef = useRef<google.maps.Marker | null>(null);

  // Initialise map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    mapRef.current = new window.google.maps.Map(containerRef.current, {
      center: { lat: center.lat, lng: center.lon },
      zoom: 12,
      mapTypeControl: false,
      streetViewControl: false,
      fullscreenControl: true,
      zoomControl: true,
      styles: [
        { featureType: "poi", elementType: "labels", stylers: [{ visibility: "off" }] },
        { featureType: "transit", stylers: [{ visibility: "simplified" }] },
      ],
    });
    infoWindowRef.current = new window.google.maps.InfoWindow();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Pan to new centre
  useEffect(() => {
    mapRef.current?.panTo({ lat: center.lat, lng: center.lon });
  }, [center.lat, center.lon]);

  // User location blue dot
  useEffect(() => {
    if (!mapRef.current) return;
    userMarkerRef.current?.setMap(null);
    if (userLocation) {
      userMarkerRef.current = new window.google.maps.Marker({
        position: { lat: userLocation.lat, lng: userLocation.lon },
        map: mapRef.current,
        title: "Your location",
        icon: {
          path: window.google.maps.SymbolPath.CIRCLE,
          scale: 8,
          fillColor: "#3B82F6",
          fillOpacity: 1,
          strokeColor: "#ffffff",
          strokeWeight: 2,
        },
        zIndex: 1000,
      });
    }
  }, [userLocation]);

  // Hospital markers
  useEffect(() => {
    if (!mapRef.current) return;
    markersRef.current.forEach((m) => m.setMap(null));
    markersRef.current = [];

    hospitals.forEach((h) => {
      if (h.latitude == null || h.longitude == null) return;
      const isSelected = h.id === selectedId;
      const isActive = h.live_queue_enabled;

      const marker = new window.google.maps.Marker({
        position: { lat: h.latitude, lng: h.longitude },
        map: mapRef.current!,
        title: h.name,
        icon: {
          path: window.google.maps.SymbolPath.CIRCLE,
          scale: isSelected ? 11 : isActive ? 8 : 6,
          fillColor: isActive ? "#C0735E" : "#6B7280",
          fillOpacity: 0.9,
          strokeColor: "#ffffff",
          strokeWeight: isSelected ? 3 : 2,
        },
        zIndex: isSelected ? 100 : isActive ? 10 : 1,
      });

      marker.addListener("click", () => {
        onSelect(h.id);
        if (infoWindowRef.current && mapRef.current) {
          const demoNote = h.is_demo ? ' <span style="color:#92400E;font-size:10px;font-weight:700">DEMO</span>' : "";
          const queueNote = h.live_queue_enabled && h.estimated_wait_minutes != null
            ? `<div style="margin-top:4px;font-size:12px;color:#374151">⏱ ~${h.estimated_wait_minutes} min wait · ${h.current_queue_length ?? 0} waiting</div>`
            : !h.live_queue_enabled
            ? `<div style="margin-top:4px;font-size:11px;color:#9CA3AF">Queue integration unavailable</div>`
            : "";
          const directionsUrl = `https://www.google.com/maps/dir/?api=1&destination=${h.latitude},${h.longitude}`;
          infoWindowRef.current.setContent(`
            <div style="font-family:sans-serif;max-width:220px;padding:4px 2px">
              <div style="font-weight:700;font-size:13px;color:#1F2937">${h.name}${demoNote}</div>
              ${h.locality ? `<div style="font-size:11px;color:#6B7280;margin-top:2px">${h.locality}${h.pincode ? ` · ${h.pincode}` : ""}</div>` : ""}
              ${queueNote}
              <div style="margin-top:8px;display:flex;gap:8px">
                ${h.live_queue_enabled ? `<a href="/hospitals/${h.id}" style="font-size:11px;color:#C0735E;font-weight:600;text-decoration:none">View Queue →</a>` : ""}
                <a href="${directionsUrl}" target="_blank" rel="noreferrer" style="font-size:11px;color:#3B82F6;text-decoration:none">Directions ↗</a>
              </div>
            </div>
          `);
          infoWindowRef.current.open(mapRef.current, marker);
        }
      });
      markersRef.current.push(marker);
    });
  }, [hospitals, selectedId, onSelect]);

  return (
    <div className="relative overflow-hidden rounded-lg border border-stone/50 bg-chalk-deep shadow-soft">
      <div ref={containerRef} className="h-[360px] w-full lg:h-[520px]" aria-label="Chennai hospitals map (Google Maps)" />
      <div className="flex items-center justify-between border-t border-stone/40 bg-surface px-3 py-1.5 text-xs text-slate-soft">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-terracotta" /> Live queue active
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-slate-soft" /> Directory listing
          </span>
        </div>
        <span>Powered by Google Maps</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// MapLibre fallback implementation
// ---------------------------------------------------------------------------

function MapLibreView({
  hospitals,
  center,
  userLocation,
  selectedId,
  onSelect,
}: HospitalMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const [tileError, setTileError] = useState(false);

  useEffect(() => {
    if (!containerRef.current) return;
    try {
      const styleUrl =
        import.meta.env.VITE_MAP_STYLE_URL ||
        "https://tiles.openfreemap.org/styles/positron";
      const map = new maplibregl.Map({
        container: containerRef.current,
        style: styleUrl,
        center: [center.lon, center.lat],
        zoom: 12,
        attributionControl: { compact: false },
      });
      map.on("error", () => setTileError(true));
      mapRef.current = map;
      return () => {
        map.remove();
        mapRef.current = null;
      };
    } catch {
      setTileError(true);
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    mapRef.current?.flyTo({ center: [center.lon, center.lat], zoom: 12, duration: 500 });
  }, [center.lat, center.lon]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    if (userLocation) {
      const el = document.createElement("div");
      el.className =
        "h-4 w-4 rounded-full border-2 border-white bg-slate shadow ring-4 ring-slate/20";
      el.title = "Your search area";
      markersRef.current.push(
        new maplibregl.Marker({ element: el })
          .setLngLat([userLocation.lon, userLocation.lat])
          .addTo(map)
      );
    }

    hospitals.forEach((h) => {
      if (h.latitude == null || h.longitude == null) return;
      const el = document.createElement("button");
      el.type = "button";
      el.setAttribute("aria-label", h.name);
      const isSelected = h.id === selectedId;
      if (h.live_queue_enabled) {
        el.className = `rounded-full border-2 border-white bg-terracotta shadow transition-transform ${
          isSelected ? "h-6 w-6 scale-110 ring-2 ring-slate" : "h-4 w-4"
        }`;
      } else {
        el.className = `rounded-full border border-white bg-slate-soft/75 shadow ${
          isSelected ? "h-5 w-5 ring-2 ring-terracotta" : "h-3 w-3"
        }`;
      }
      el.addEventListener("click", () => onSelect(h.id));
      markersRef.current.push(
        new maplibregl.Marker({ element: el })
          .setLngLat([h.longitude, h.latitude])
          .addTo(map)
      );
    });
  }, [hospitals, selectedId, userLocation, onSelect]);

  if (tileError) {
    return (
      <div className="flex h-72 flex-col items-center justify-center rounded-lg border border-stone/50 bg-chalk-deep p-6 text-center text-sm text-slate-soft">
        <p className="font-semibold text-slate">Map tiles are temporarily unavailable</p>
        <p className="mt-1">All Chennai hospitals and distances remain available in the synced list.</p>
      </div>
    );
  }

  return (
    <div className="relative overflow-hidden rounded-lg border border-stone/50 bg-chalk-deep shadow-soft">
      <div ref={containerRef} className="h-[360px] w-full lg:h-[520px]" aria-label="Chennai hospitals map" />
      <div className="flex items-center justify-between border-t border-stone/40 bg-surface px-3 py-1.5 text-xs text-slate-soft">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-terracotta" /> Live queue active
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-slate-soft" /> Directory listing
          </span>
        </div>
        <span>© OpenStreetMap contributors</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main exported component – selects the appropriate renderer
// ---------------------------------------------------------------------------

export const HospitalMap: React.FC<HospitalMapProps> = (props) => {
  const [useGoogle, setUseGoogle] = useState(false);
  const [googleReady, setGoogleReady] = useState(false);
  const [googleError, setGoogleError] = useState(false);

  const initGoogle = useCallback(async (key: string) => {
    try {
      await loadGoogleMapsScript(key);
      setGoogleReady(true);
    } catch {
      setGoogleError(true);
    }
  }, []);

  useEffect(() => {
    // Priority 1: build-time env var (fastest)
    const envKey = import.meta.env.VITE_GOOGLE_MAPS_API_KEY as string | undefined;
    if (envKey && envKey.trim() && !envKey.startsWith("YOUR_")) {
      setUseGoogle(true);
      void initGoogle(envKey);
      return;
    }

    // Priority 2: fetch from backend config endpoint (key may differ per env)
    fetch("/api/v1/config/maps")
      .then((r) => r.json())
      .then((data: { browser_api_key?: string; has_google_maps?: boolean }) => {
        const key = data?.browser_api_key;
        if (key && key.trim() && !key.startsWith("YOUR_")) {
          setUseGoogle(true);
          void initGoogle(key);
        }
        // else: fall through to MapLibre
      })
      .catch(() => {
        // Backend not reachable – use MapLibre
      });
  }, [initGoogle]);

  if (useGoogle && !googleError) {
    if (!googleReady) {
      return (
        <div className="flex h-[360px] items-center justify-center rounded-lg border border-stone/50 bg-chalk-deep text-sm text-slate-soft lg:h-[520px]">
          Loading Google Maps…
        </div>
      );
    }
    return <GoogleMapsView {...props} />;
  }

  return <MapLibreView {...props} />;
};

// Augment global window for TypeScript – Google Maps JS API attaches to window.google
/* eslint-disable @typescript-eslint/no-explicit-any */
declare namespace google {
  namespace maps {
    type Map = any;
    type Marker = any;
    type InfoWindow = any;
  }
}

declare global {
  interface Window {
    google: any;
  }
}
