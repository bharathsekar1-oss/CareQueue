import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { CheckCircle2, FastForward, MapPin, RefreshCw } from "lucide-react";
import { api, formatApiError, wsQueueUrl } from "../services/api";
import { StatusChip } from "../components/StatusChip";
import type { QueueTokenView } from "../types";

export const TokenTrackerPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { t } = useTranslation();
  const [travelMin, setTravelMin] = useState(20);
  const [liveConnected, setLiveConnected] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const tokenQuery = useQuery({
    queryKey: ["token", id],
    queryFn: async () => (await api.get(`/queues/tokens/${id}`)).data as QueueTokenView,
    enabled: Boolean(id),
    refetchInterval: liveConnected ? 30000 : 8000,
    retry: 1,
  });

  const leaveAtQuery = useQuery({
    queryKey: ["leave-at", id, travelMin],
    queryFn: async () =>
      (await api.get("/predictions/leave-at", { params: { token_id: id, travel_minutes: travelMin } })).data as {
        note: string;
        recommended_leave_at: string;
        leave_in_minutes: number;
      },
    enabled: Boolean(id) && tokenQuery.data?.status === "WAITING",
  });

  useEffect(() => {
    const hospitalId = tokenQuery.data?.hospital_id;
    const deptId = tokenQuery.data?.department_id;
    if (!hospitalId) return;

    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsQueueUrl(hospitalId, deptId));
      ws.onopen = () => setLiveConnected(true);
      ws.onmessage = () => {
        void tokenQuery.refetch();
      };
      ws.onclose = () => setLiveConnected(false);
      ws.onerror = () => setLiveConnected(false);
    } catch {
      setLiveConnected(false);
    }
    return () => {
      ws?.close();
    };
  }, [tokenQuery.data?.hospital_id, tokenQuery.data?.department_id]);

  const handleCancel = async () => {
    if (!id || actionBusy) return;
    setActionError(null);
    try {
      setActionBusy(true);
      await api.post(`/queues/tokens/${id}/cancel`);
      await tokenQuery.refetch();
    } catch (err: unknown) {
      setActionError(formatApiError(err, "Could not cancel token."));
    } finally {
      setActionBusy(false);
    }
  };

  const handleCheckIn = async () => {
    if (!id || actionBusy) return;
    setActionError(null);
    try {
      setActionBusy(true);
      await api.post(`/queues/tokens/${id}/check-in`);
      await tokenQuery.refetch();
    } catch (err: unknown) {
      setActionError(formatApiError(err, "Could not check in."));
    } finally {
      setActionBusy(false);
    }
  };

  const handleDemoAdvance = async () => {
    if (!id || actionBusy) return;
    setActionError(null);
    try {
      setActionBusy(true);
      await api.post(`/queues/demo/advance/${id}`);
      await tokenQuery.refetch();
    } catch (err: unknown) {
      setActionError(formatApiError(err, "Could not advance demo token."));
    } finally {
      setActionBusy(false);
    }
  };

  if (tokenQuery.isLoading) {
    return (
      <div className="rounded-lg border border-stone/40 bg-surface p-8 text-sm text-slate-soft">
        Loading token status…
      </div>
    );
  }
  if (tokenQuery.isError || !tokenQuery.data) {
    return (
      <div className="rounded-lg border border-priority/40 bg-surface p-8 text-sm text-priority">
        <p className="font-semibold">Could not load token.</p>
        <p className="mt-1 text-xs text-slate-soft">{formatApiError(tokenQuery.error, "Token unavailable.")}</p>
        <button
          type="button"
          onClick={() => void tokenQuery.refetch()}
          className="mt-4 inline-flex min-h-[40px] items-center gap-1.5 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Retry</span>
        </button>
      </div>
    );
  }

  const tok = tokenQuery.data;
  const canAdvanceDemo =
    Boolean(tok.is_demo) &&
    ["BOOKED", "CHECKED_IN", "WAITING", "CALLED", "IN_CONSULTATION"].includes(tok.status);

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div aria-live="polite" className="sr-only">
        {tok.queue_position ? `Your queue position is ${tok.queue_position}` : `Token status is ${tok.status}`}
      </div>

      <section className="card-3d rounded-2xl p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-soft">{t("token.yourToken")}</p>
              {tok.is_demo && (
                <span className="rounded-full border border-amber-400/70 bg-amber-50 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-900">
                  DEMO MODE
                </span>
              )}
            </div>
            <p className="mt-1 text-5xl font-bold tracking-tight tabular-nums text-slate sm:text-6xl">
              {tok.token_number}
            </p>
            <p className="mt-1 text-sm font-semibold text-slate">{tok.hospital_name || "CareQueue Hospital"}</p>
            {tok.hospital_address && (
              <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-soft">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>{tok.hospital_address}</span>
              </p>
            )}
            <p className="mt-1 text-xs font-medium text-slate-soft">
              {tok.department_name || "Outpatient Queue"}
              {tok.doctor_name ? ` · ${tok.doctor_name}` : ""}
              {tok.created_at ? ` · Booked ${new Date(tok.created_at).toLocaleString()}` : ""}
            </p>
          </div>
          <StatusChip status={tok.status} />
        </div>

        {tok.priority_note && (
          <p className="mt-3 rounded-md bg-terracotta-tint px-3 py-2 text-xs font-semibold text-slate">
            {tok.priority_note}
          </p>
        )}

        <div className="inset-well mt-6 grid grid-cols-3 gap-3 rounded-2xl p-4 text-center tabular-nums">
          <div>
            <p className="text-xs text-slate-soft">{t("token.position")}</p>
            <p className="mt-1 text-2xl font-bold text-slate">{tok.queue_position ?? "—"}</p>
          </div>
          <div>
            <p className="text-xs text-slate-soft">{t("token.ahead")}</p>
            <p className="mt-1 text-2xl font-bold text-slate">{tok.patients_ahead ?? "—"}</p>
          </div>
          <div>
            <p className="text-xs text-slate-soft">{t("token.estimatedWait")}</p>
            <p className="mt-1 text-2xl font-bold text-slate">
              {tok.estimated_wait_min != null && tok.estimated_wait_max != null
                ? `≈ ${Math.round(tok.estimated_wait_min)}–${Math.round(tok.estimated_wait_max)}m`
                : "—"}
            </p>
          </div>
        </div>

        <p className="mt-3 text-xs text-slate-soft">{t("token.estimateOnly")}</p>

        {actionError && (
          <div role="alert" className="mt-3 rounded-md border border-priority/40 bg-chalk p-3 text-xs font-medium text-priority">
            {actionError}
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-stone/30 pt-4 text-xs text-slate-soft">
          <span>
            {t("token.lastUpdated")}: {new Date(tok.last_updated_at).toLocaleTimeString()} ·{" "}
            {liveConnected ? "Live WebSocket connected" : "Auto-refreshing"}
          </span>
          <div className="flex items-center gap-2">
            <Link
              to="/dashboard"
              className="btn-3d-secondary inline-flex min-h-[36px] items-center rounded-full px-3.5 text-xs font-semibold text-slate"
            >
              Patient Dashboard
            </Link>
            <button
              type="button"
              onClick={() => void tokenQuery.refetch()}
              className="btn-3d-secondary inline-flex min-h-[36px] items-center gap-1 rounded-full px-3.5 text-xs font-semibold text-slate"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${tokenQuery.isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {tok.status === "WAITING" && (
          <div className="mt-6 rounded-lg border border-stone/40 bg-chalk p-4">
            <h2 className="text-sm font-bold text-slate">{t("token.leaveAtHelper")}</h2>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <label htmlFor="travel-min" className="text-xs text-slate-soft">
                {t("token.travelMinutes")}
              </label>
              <input
                id="travel-min"
                type="number"
                min={0}
                max={120}
                value={travelMin}
                onChange={(e) => setTravelMin(Math.max(0, Number(e.target.value)))}
                className="w-24 rounded-md border border-stone/60 bg-surface px-2.5 py-1.5 text-sm tabular-nums text-slate"
              />
            </div>
            {leaveAtQuery.data && <p className="mt-2 text-sm font-medium text-slate">{leaveAtQuery.data.note}</p>}
          </div>
        )}

        <div className="mt-6 flex flex-wrap gap-3">
          {tok.status === "BOOKED" && (
            <button
              type="button"
              disabled={actionBusy}
              onClick={handleCheckIn}
              className="btn-3d inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-5 text-sm font-semibold text-white disabled:opacity-60"
            >
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              <span>{actionBusy ? "Checking in…" : "Check In Now"}</span>
            </button>
          )}
          {(tok.can_cancel ?? ["BOOKED", "CHECKED_IN", "WAITING"].includes(tok.status)) && (
            <button
              type="button"
              disabled={actionBusy}
              onClick={handleCancel}
              className="inline-flex min-h-[44px] items-center rounded-full border border-slate px-5 text-sm font-semibold text-slate hover:bg-chalk-deep disabled:opacity-60"
            >
              {actionBusy ? "Cancelling…" : t("token.cancelToken")}
            </button>
          )}
          {canAdvanceDemo && (
            <button
              type="button"
              disabled={actionBusy}
              onClick={handleDemoAdvance}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-amber-500 bg-amber-50 px-5 text-sm font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-60"
            >
              <FastForward className="h-4 w-4" aria-hidden="true" />
              <span>{actionBusy ? "Simulating…" : "Simulate Next Step (Demo)"}</span>
            </button>
          )}
        </div>
      </section>
    </div>
  );
};
