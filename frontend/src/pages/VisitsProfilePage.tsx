import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { CheckCircle2, Clock, MapPin, RefreshCw, Users } from "lucide-react";
import { api, formatApiError } from "../services/api";
import { useAuth } from "../contexts/AuthContext";
import { StatusChip } from "../components/StatusChip";
import type { TokenStatus } from "../types";

interface PatientVisitItem {
  token_id: string;
  token_number: string;
  hospital_id: string;
  hospital_name: string;
  hospital_address?: string | null;
  department_id: string;
  department_name: string;
  doctor_id?: string | null;
  doctor_name?: string | null;
  status: TokenStatus;
  token_date: string;
  queue_position?: number | null;
  patients_ahead?: number | null;
  estimated_wait_minutes?: number | null;
  is_demo?: boolean;
  can_cancel?: boolean;
  created_at: string;
  completed_at?: string | null;
}

export const VisitsPage: React.FC = () => {
  const [busyTokenId, setBusyTokenId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const visitsQuery = useQuery({
    queryKey: ["my-visits"],
    queryFn: async () =>
      (await api.get("/patients/me/visits")).data as {
        visits: PatientVisitItem[];
      },
    refetchInterval: 15000,
    retry: 1,
  });

  const handleCancel = async (tokenId: string) => {
    if (busyTokenId) return;
    setActionError(null);
    try {
      setBusyTokenId(tokenId);
      await api.post(`/queues/tokens/${tokenId}/cancel`);
      await visitsQuery.refetch();
    } catch (err: unknown) {
      setActionError(formatApiError(err, "Could not cancel booking."));
    } finally {
      setBusyTokenId(null);
    }
  };

  const handleCheckIn = async (tokenId: string) => {
    if (busyTokenId) return;
    setActionError(null);
    try {
      setBusyTokenId(tokenId);
      await api.post(`/queues/tokens/${tokenId}/check-in`);
      await visitsQuery.refetch();
    } catch (err: unknown) {
      setActionError(formatApiError(err, "Could not check in."));
    } finally {
      setBusyTokenId(null);
    }
  };

  const visits = visitsQuery.data?.visits || [];
  const activeVisits = visits.filter((v) =>
    ["BOOKED", "CHECKED_IN", "WAITING", "CALLED", "IN_CONSULTATION"].includes(v.status)
  );
  const pastVisits = visits.filter(
    (v) => !["BOOKED", "CHECKED_IN", "WAITING", "CALLED", "IN_CONSULTATION"].includes(v.status)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate">Patient Dashboard</h1>
          <p className="text-sm text-slate-soft">Your active tokens, queue positions, and previous visits.</p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => void visitsQuery.refetch()}
            disabled={visitsQuery.isFetching}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-full border border-stone/60 px-4 text-xs font-semibold text-slate hover:bg-chalk-deep disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${visitsQuery.isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            <span>{visitsQuery.isFetching ? "Refreshing…" : "Refresh"}</span>
          </button>
          <Link
            to="/find-care"
            className="inline-flex min-h-[40px] items-center rounded-full btn-3d px-4 text-xs font-semibold text-white"
          >
            Book New Token
          </Link>
        </div>
      </div>

      {actionError && (
        <div role="alert" className="rounded-lg border border-priority/40 bg-surface p-4 text-sm text-priority">
          {actionError}
        </div>
      )}

      {visitsQuery.isLoading && (
        <div className="card-3d rounded-2xl p-6 text-sm text-slate-soft">
          Loading your bookings…
        </div>
      )}

      {visitsQuery.isError && (
        <div className="rounded-lg border border-priority/40 bg-surface p-6 text-sm text-priority">
          <p className="font-semibold">Could not load your bookings.</p>
          <p className="mt-1 text-xs text-slate-soft">{formatApiError(visitsQuery.error)}</p>
          <button
            type="button"
            onClick={() => void visitsQuery.refetch()}
            className="mt-3 inline-flex min-h-[38px] items-center gap-1.5 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {!visitsQuery.isLoading && !visitsQuery.isError && visits.length === 0 && (
        <div className="card-3d rounded-2xl p-6 text-sm text-slate-soft">
          No bookings recorded yet.{" "}
          <Link to="/find-care" className="font-semibold text-slate underline">
            Find care in Chennai
          </Link>
          .
        </div>
      )}

      {activeVisits.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-bold text-slate">Active Bookings</h2>
          <div className="grid gap-4">
            {activeVisits.map((v) => (
              <div key={v.token_id} className="rounded-lg border border-stone/50 bg-surface p-5 ">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-3xl font-bold tabular-nums text-slate">{v.token_number}</span>
                      {v.is_demo && (
                        <span className="rounded-full border border-amber-400/70 bg-amber-50 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-900">
                          DEMO MODE
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-base font-bold text-slate">{v.hospital_name}</p>
                    {v.hospital_address && (
                      <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-soft">
                        <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        <span>{v.hospital_address}</span>
                      </p>
                    )}
                    <p className="mt-1 text-xs text-slate-soft">
                      Department: <strong className="text-slate">{v.department_name}</strong>
                      {v.doctor_name ? (
                        <>
                          {" "}
                          · Doctor: <strong className="text-slate">{v.doctor_name}</strong>
                        </>
                      ) : null}
                    </p>
                    <p className="mt-0.5 text-xs text-slate-soft">
                      Booked: {new Date(v.created_at).toLocaleString()}
                    </p>
                  </div>
                  <StatusChip status={v.status} />
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 rounded-md bg-chalk p-3 text-xs tabular-nums sm:grid-cols-3">
                  <div className="flex items-center gap-1.5 text-slate">
                    <Users className="h-3.5 w-3.5 text-slate-soft" aria-hidden="true" />
                    <span>Patients ahead: <strong>{v.patients_ahead ?? "—"}</strong></span>
                  </div>
                  <div className="flex items-center gap-1.5 text-slate">
                    <Clock className="h-3.5 w-3.5 text-terracotta" aria-hidden="true" />
                    <span>
                      Est. wait:{" "}
                      <strong>
                        {v.estimated_wait_minutes != null ? `~${Math.round(v.estimated_wait_minutes)} min` : "—"}
                      </strong>
                    </span>
                  </div>
                  <div className="text-slate-soft">
                    Position: <strong className="text-slate">{v.queue_position ?? "—"}</strong>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2.5">
                  <Link
                    to={`/tokens/${v.token_id}`}
                    className="inline-flex min-h-[40px] items-center rounded-full btn-3d px-4 text-xs font-semibold text-white"
                  >
                    Live Token Tracker
                  </Link>
                  {v.status === "BOOKED" && (
                    <button
                      type="button"
                      disabled={busyTokenId === v.token_id}
                      onClick={() => void handleCheckIn(v.token_id)}
                      className="inline-flex min-h-[40px] items-center gap-1 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep disabled:opacity-60"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{busyTokenId === v.token_id ? "Checking in…" : "Check In"}</span>
                    </button>
                  )}
                  {(v.can_cancel ?? ["BOOKED", "CHECKED_IN", "WAITING"].includes(v.status)) && (
                    <button
                      type="button"
                      disabled={busyTokenId === v.token_id}
                      onClick={() => void handleCancel(v.token_id)}
                      className="inline-flex min-h-[40px] items-center rounded-full border border-priority px-4 text-xs font-semibold text-priority hover:bg-terracotta-tint disabled:opacity-60"
                    >
                      {busyTokenId === v.token_id ? "Cancelling…" : "Cancel Booking"}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {pastVisits.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-bold text-slate">Previous Bookings</h2>
          <div className="grid gap-3">
            {pastVisits.map((v) => (
              <Link
                key={v.token_id}
                to={`/tokens/${v.token_id}`}
                className="flex flex-wrap items-center justify-between gap-3 card-3d rounded-2xl p-4  hover:border-terracotta"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <p className="text-lg font-bold tabular-nums text-slate">{v.token_number}</p>
                    {v.is_demo && (
                      <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                        DEMO
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-medium text-slate">{v.hospital_name}</p>
                  <p className="text-xs text-slate-soft">
                    {v.department_name}
                    {v.doctor_name ? ` · ${v.doctor_name}` : ""} · {new Date(v.created_at).toLocaleString()}
                  </p>
                </div>
                <StatusChip status={v.status} />
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

export const ProfilePrivacyPage: React.FC = () => {
  const { user, logout, refreshUser } = useAuth();
  const { i18n } = useTranslation();
  const [homeLocality, setHomeLocality] = useState(user?.home_locality || "");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      setBusy(true);
      await api.patch("/auth/me", {
        home_locality: homeLocality || null,
        preferred_language: i18n.language === "ta" ? "ta" : "en",
      });
      await refreshUser();
      setStatusMsg("Profile preferences saved.");
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err, "Could not save preferences."));
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async () => {
    if (busy) return;
    setErrorMsg(null);
    try {
      setBusy(true);
      const { data } = await api.get("/auth/me/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "carequeue-my-data.json";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err, "Could not export data."));
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteAccount = async () => {
    if (busy) return;
    if (!window.confirm("Permanently delete and anonymize your CareQueue account?")) return;
    setErrorMsg(null);
    try {
      setBusy(true);
      await api.delete("/auth/me");
      await logout();
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err, "Could not delete account."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <section className="card-3d rounded-2xl p-6 ">
        <h1 className="text-2xl font-bold text-slate">Profile &amp; Privacy Controls</h1>
        <p className="mt-1 text-sm text-slate-soft">
          Signed in as {user?.email} ({user?.role}). Exact GPS coordinates are never stored.
        </p>

        <form onSubmit={handleSave} className="mt-4 space-y-4">
          <div>
            <label htmlFor="home-loc" className="block text-xs font-semibold text-slate-soft">
              Saved home locality (text only, e.g. Adyar)
            </label>
            <input
              id="home-loc"
              value={homeLocality}
              onChange={(e) => setHomeLocality(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
            />
          </div>
          {statusMsg && <p className="text-xs font-semibold text-success">{statusMsg}</p>}
          {errorMsg && <p role="alert" className="text-xs font-semibold text-priority">{errorMsg}</p>}
          <button
            type="submit"
            disabled={busy}
            className="inline-flex min-h-[44px] items-center rounded-full btn-3d px-6 text-sm font-semibold text-white disabled:opacity-60"
          >
            {busy ? "Saving…" : "Save preferences"}
          </button>
        </form>
      </section>

      <section className="card-3d rounded-2xl p-6  space-y-3">
        <h2 className="text-lg font-bold text-slate">Your Data Controls</h2>
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleExport()}
            className="inline-flex min-h-[44px] items-center rounded-full border border-slate px-5 text-sm font-semibold text-slate hover:bg-chalk-deep disabled:opacity-60"
          >
            Export my data (JSON)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleDeleteAccount()}
            className="inline-flex min-h-[44px] items-center rounded-full border border-priority px-5 text-sm font-semibold text-priority hover:bg-terracotta-tint disabled:opacity-60"
          >
            Delete my account
          </button>
        </div>
      </section>
    </div>
  );
};
