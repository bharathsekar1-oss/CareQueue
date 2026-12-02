import React, { useMemo, useState } from "react";
import axios from "axios";
import { useNavigate, useParams, Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { CheckCircle2, Clock, ExternalLink, MapPin, Phone, RefreshCw, ShieldCheck, Users, X } from "lucide-react";
import { api, formatApiError } from "../services/api";
import { useAuth } from "../contexts/AuthContext";
import type { DepartmentSummary, HospitalCard } from "../types";

interface HospitalDoctorItem {
  id: string;
  full_name: string;
  specialization: string;
  availability_status: string;
  is_available: boolean;
  status_reason: string | null;
  department_ids?: string[];
}

interface HospitalDetailResponse extends HospitalCard {
  join_request_count: number;
  departments: DepartmentSummary[];
  doctors: HospitalDoctorItem[];
}

interface ExistingBooking {
  token_id: string;
  token_number: string;
  department_name: string;
  status: string;
  created_at: string | null;
}

export const HospitalDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();

  const [joinSuccess, setJoinSuccess] = useState(false);
  const [joinBusy, setJoinBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  // When the backend returns 409 ACTIVE_BOOKING_EXISTS, we show the existing booking
  const [existingBooking, setExistingBooking] = useState<ExistingBooking | null>(null);

  // Explicit booking confirmation modal state (token is NEVER generated on page load or button click alone)
  const [bookingModalOpen, setBookingModalOpen] = useState(false);
  const [selectedDeptId, setSelectedDeptId] = useState<string>("");
  const [selectedDoctorId, setSelectedDoctorId] = useState<string>("");
  const [bookAheadOnly, setBookAheadOnly] = useState(false);
  const [submittingBooking, setSubmittingBooking] = useState(false);

  const detailQuery = useQuery({
    queryKey: ["hospital-detail", id],
    queryFn: async () => (await api.get(`/hospitals/${id}`)).data as HospitalDetailResponse,
    enabled: Boolean(id),
    refetchInterval: 15000,
    retry: 1,
  });

  const h = detailQuery.data;

  const selectedDept = useMemo(
    () => h?.departments.find((d) => d.id === selectedDeptId) || h?.departments[0] || null,
    [h, selectedDeptId]
  );

  const eligibleDoctors = useMemo(() => {
    if (!h || !selectedDept) return [];
    return h.doctors.filter(
      (doc) =>
        doc.is_available &&
        (!doc.department_ids || doc.department_ids.length === 0 || doc.department_ids.includes(selectedDept.id))
    );
  }, [h, selectedDept]);

  const openBookingModal = (departmentId: string) => {
    setErrorMsg(null);
    setExistingBooking(null);
    if (!user) {
      navigate("/login");
      return;
    }
    setSelectedDeptId(departmentId);
    setSelectedDoctorId("");
    setBookAheadOnly(false);
    setBookingModalOpen(true);
  };

  const handleConfirmBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!h || !selectedDept || submittingBooking) return;
    setErrorMsg(null);
    setExistingBooking(null);
    try {
      setSubmittingBooking(true);
      const { data } = await api.post("/queues/tokens", {
        hospital_id: h.id,
        department_id: selectedDept.id,
        doctor_id: selectedDoctorId || null,
        book_only: bookAheadOnly,
      });
      setBookingModalOpen(false);
      navigate(`/tokens/${data.id}`);
    } catch (err: unknown) {
      if (axios.isAxiosError(err)) {
        if (err.response?.status === 401) {
          setBookingModalOpen(false);
          setErrorMsg("Your session has expired. Please sign in again to book a token.");
          return;
        }
        // Handle structured 409 ACTIVE_BOOKING_EXISTS
        if (err.response?.status === 409) {
          const detail = err.response.data?.detail;
          if (detail && typeof detail === "object" && detail.error_code === "ACTIVE_BOOKING_EXISTS") {
            setExistingBooking(detail.existing_booking as ExistingBooking);
            setErrorMsg(detail.message as string);
            return;
          }
        }
      }
      setErrorMsg(formatApiError(err, "Could not generate token. Please try again."));
    } finally {
      setSubmittingBooking(false);
    }
  };

  const handleAskToJoin = async () => {
    if (joinBusy) return;
    setErrorMsg(null);
    try {
      setJoinBusy(true);
      await api.post(`/hospitals/${id}/join-request`, { note: "Patient requested CareQueue onboarding" });
      setJoinSuccess(true);
      void detailQuery.refetch();
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err, "Rate limit reached or request failed. Please try later."));
    } finally {
      setJoinBusy(false);
    }
  };

  if (detailQuery.isLoading) {
    return (
      <div className="rounded-lg border border-stone/40 bg-surface p-8 text-sm text-slate-soft">
        Loading hospital &amp; live queue information…
      </div>
    );
  }
  if (detailQuery.isError || !h) {
    return (
      <div className="rounded-lg border border-priority/40 bg-surface p-8 text-sm text-priority">
        <p className="font-semibold">Could not load hospital details.</p>
        <p className="mt-1 text-xs text-slate-soft">{formatApiError(detailQuery.error, "Hospital not found or server unreachable.")}</p>
        <div className="mt-4 flex gap-3">
          <button
            type="button"
            onClick={() => void detailQuery.refetch()}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Retry</span>
          </button>
          <Link
            to="/find-care"
            className="inline-flex min-h-[40px] items-center rounded-full border border-stone/60 px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            Back to Find Care
          </Link>
        </div>
      </div>
    );
  }

  const directionsUrl =
    h.latitude != null && h.longitude != null
      ? `https://www.google.com/maps/dir/?api=1&destination=${h.latitude},${h.longitude}`
      : null;

  return (
    <div className="space-y-6">
      <section className="card-3d rounded-2xl p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold ${
                  h.live_queue_enabled ? "bg-terracotta-tint text-slate" : "bg-chalk-deep text-slate-soft"
                }`}
              >
                {h.live_queue_enabled ? "Queue Booking Available" : `${h.onboarding_state} · Directory Listing`}
              </span>
              {h.verification_status === "verified" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-300 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-900">
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Verified Directory</span>
                </span>
              )}
              {(h.is_demo || h.queue_is_simulated) && (
                <span className="rounded-full border border-amber-400/70 bg-amber-50 px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-amber-900">
                  {h.verification_status === "verified" ? "DEMO MODE (SIMULATED QUEUE)" : "DEMO FACILITY"}
                </span>
              )}
            </div>
            <h1 className="mt-2 text-2xl font-bold text-slate sm:text-3xl">{h.name}</h1>
            {i18n.language === "ta" && h.name_ta && <p className="text-sm text-slate-soft">{h.name_ta}</p>}
            <p className="mt-2 flex items-center gap-1.5 text-sm text-slate-soft">
              <MapPin className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{h.address_text || h.locality || "Address not listed"}</span>
            </p>
            <p className="mt-1 text-xs text-slate-soft">
              Locality: {h.locality || "Chennai"} {h.pincode ? `· ${h.pincode}` : ""} · Phone: {h.phone || "Not listed"} · Hours:{" "}
              {h.opening_hours_raw || "Not listed"}
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5">
            {h.phone && (
              <a
                href={`tel:${h.phone}`}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-slate px-4 text-sm font-semibold text-slate hover:bg-chalk-deep"
              >
                <Phone className="h-4 w-4" aria-hidden="true" />
                <span>{t("location.callHospital")}</span>
              </a>
            )}
            {directionsUrl && (
              <a
                href={directionsUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex min-h-[44px] items-center gap-2 rounded-full border border-stone/60 px-4 text-sm font-semibold text-slate hover:bg-chalk-deep"
              >
                <ExternalLink className="h-4 w-4" aria-hidden="true" />
                <span>{t("location.directions")}</span>
              </a>
            )}
            {h.live_queue_enabled && (
              <Link
                to={`/display/${h.id}`}
                className="inline-flex min-h-[44px] items-center rounded-full border border-stone/60 px-4 text-sm font-semibold text-slate hover:bg-chalk-deep"
              >
                Waiting-room display
              </Link>
            )}
          </div>
        </div>
      </section>

      {errorMsg && (
        <div role="alert" className="rounded-lg border border-priority/40 bg-surface p-4 text-sm text-priority">
          <p>{errorMsg}</p>
          {/* Show existing booking details if this is a duplicate booking error */}
          {existingBooking && (
            <div className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
              <p className="font-semibold">Your active token at this hospital:</p>
              <p className="mt-1">
                Token <strong>{existingBooking.token_number}</strong> · {existingBooking.department_name} · Status:{" "}
                <strong>{existingBooking.status}</strong>
              </p>
              <Link
                to={`/tokens/${existingBooking.token_id}`}
                className="mt-2 inline-flex min-h-[36px] items-center rounded-full bg-amber-800 px-4 text-xs font-semibold text-white hover:bg-amber-900"
              >
                View My Existing Token →
              </Link>
            </div>
          )}
        </div>
      )}

      {!h.live_queue_enabled ? (
        <section className="card-3d rounded-2xl p-6">
          <h2 className="text-lg font-bold text-slate">{t("location.discoveredNotice")}</h2>
          <p className="mt-2 text-sm text-slate-soft">
            CareQueue does not estimate or display waiting times for hospitals that have not onboarded yet.
            {h.join_request_count > 0 ? ` (${h.join_request_count} patients have requested onboarding.)` : ""}
          </p>
          <div className="mt-4">
            <button
              type="button"
              onClick={handleAskToJoin}
              disabled={joinSuccess || joinBusy}
              className="inline-flex min-h-[44px] items-center rounded-full bg-terracotta px-6 py-2.5 text-sm font-semibold text-white transition hover:bg-terracotta-hover disabled:opacity-60"
            >
              {joinBusy ? "Submitting…" : joinSuccess ? t("location.joinRequested") : t("location.askToJoin")}
            </button>
          </div>
        </section>
      ) : (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-slate">Department Queues &amp; Token Booking</h2>
            <button
              type="button"
              onClick={() => void detailQuery.refetch()}
              disabled={detailQuery.isFetching}
              className="btn-3d-secondary inline-flex min-h-[38px] items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold text-slate disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${detailQuery.isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
              <span>{detailQuery.isFetching ? "Refreshing…" : "Refresh queues"}</span>
            </button>
          </div>

          <div className="grid gap-5 md:grid-cols-2">
            {h.departments.map((dept) => (
              <div key={dept.id} className="card-3d-interactive rounded-2xl p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-lg font-bold text-slate">{dept.name}</h3>
                      {dept.queue_status && (
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                            dept.queue_status === "BUSY"
                              ? "bg-amber-100 text-amber-900"
                              : "bg-emerald-100 text-emerald-900"
                          }`}
                        >
                          {dept.queue_status}
                        </span>
                      )}
                      {dept.is_simulated && (
                        <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                          SIMULATED
                        </span>
                      )}
                    </div>
                    {i18n.language === "ta" && dept.name_ta && <p className="text-xs text-slate-soft">{dept.name_ta}</p>}
                  </div>
                  <div className="text-right tabular-nums">
                    <p className="text-2xl font-bold text-slate">
                      ≈ {Math.round(dept.estimated_wait.wait_min)}–{Math.round(dept.estimated_wait.wait_max)}m
                    </p>
                    <p className="text-[11px] text-slate-soft">Estimate only</p>
                  </div>
                </div>

                <div className="inset-well mt-3 grid grid-cols-3 gap-2 rounded-xl px-3 py-2.5 text-xs tabular-nums">
                  <div>
                    <p className="text-[10px] uppercase text-slate-soft">Now Serving</p>
                    <p className="font-bold text-slate">{dept.current_token_number || "—"}</p>
                  </div>
                  <div>
                    <p className="text-[10px] uppercase text-slate-soft">Waiting</p>
                    <p className="font-bold text-slate">{dept.waiting_count}</p>
                  </div>
                  <div>
                    <p className="text-[10px] uppercase text-slate-soft">Avg Consult</p>
                    <p className="font-bold text-slate">{dept.avg_consultation_minutes ?? 12}m</p>
                  </div>
                </div>

                <p className="mt-2 flex items-center gap-2 text-xs text-slate-soft tabular-nums">
                  <Users className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{dept.available_doctors} doctor(s) available</span>
                  {dept.last_updated_at && (
                    <>
                      <span>·</span>
                      <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Updated {new Date(dept.last_updated_at).toLocaleTimeString()}</span>
                    </>
                  )}
                </p>
                <p className="mt-1 text-xs text-slate-soft">{dept.estimated_wait.note}</p>

                <div className="mt-4">
                  <button
                    type="button"
                    onClick={() => openBookingModal(dept.id)}
                    className="btn-3d inline-flex min-h-[44px] items-center rounded-full px-6 py-2 text-sm font-semibold text-white"
                  >
                    Book token ({dept.code})
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {bookingModalOpen && h && selectedDept && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="confirm-booking-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate/50 p-4 backdrop-blur-sm"
        >
          <div className="modal-3d w-full max-w-md rounded-2xl p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 id="confirm-booking-title" className="text-lg font-bold text-slate">
                  Confirm Token Booking
                </h2>
                <p className="text-xs text-slate-soft">{h.name}</p>
              </div>
              <button
                type="button"
                onClick={() => !submittingBooking && setBookingModalOpen(false)}
                aria-label="Close booking dialog"
                className="rounded-full p-1 text-slate-soft hover:bg-chalk-deep hover:text-slate"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleConfirmBooking} className="mt-4 space-y-4">
              <div>
                <label htmlFor="booking-dept" className="block text-xs font-semibold text-slate-soft">
                  Department
                </label>
                <select
                  id="booking-dept"
                  value={selectedDept.id}
                  onChange={(e) => {
                    setSelectedDeptId(e.target.value);
                    setSelectedDoctorId("");
                  }}
                  className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
                >
                  {h.departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} ({d.waiting_count} waiting · ~{Math.round(d.estimated_wait.estimated_wait_minutes)}m)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="booking-doctor" className="block text-xs font-semibold text-slate-soft">
                  Doctor (optional)
                </label>
                <select
                  id="booking-doctor"
                  value={selectedDoctorId}
                  onChange={(e) => setSelectedDoctorId(e.target.value)}
                  className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
                >
                  <option value="">Any available doctor ({eligibleDoctors.length} available)</option>
                  {eligibleDoctors.map((doc) => (
                    <option key={doc.id} value={doc.id}>
                      {doc.full_name} — {doc.specialization}
                    </option>
                  ))}
                </select>
              </div>

              <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-stone/40 bg-chalk p-3 text-xs text-slate">
                <input
                  type="checkbox"
                  checked={bookAheadOnly}
                  onChange={(e) => setBookAheadOnly(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-terracotta"
                />
                <span>
                  <strong>Book ahead (check in on arrival):</strong> Reserve a token as BOOKED and check in later when you reach the hospital.
                </span>
              </label>

              {errorMsg && !existingBooking && (
                <p role="alert" className="text-xs font-medium text-priority">
                  {errorMsg}
                </p>
              )}

              {/* Show existing booking info inside modal too */}
              {existingBooking && (
                <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                  <p className="font-semibold">You already have an active booking at this hospital today:</p>
                  <p className="mt-1">
                    Token <strong>{existingBooking.token_number}</strong> · {existingBooking.department_name} · {existingBooking.status}
                  </p>
                  <Link
                    to={`/tokens/${existingBooking.token_id}`}
                    className="mt-2 inline-flex min-h-[32px] items-center rounded-full bg-amber-800 px-3 text-xs font-semibold text-white hover:bg-amber-900"
                    onClick={() => setBookingModalOpen(false)}
                  >
                    View My Token →
                  </Link>
                </div>
              )}

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  disabled={submittingBooking}
                  onClick={() => setBookingModalOpen(false)}
                  className="btn-3d-secondary inline-flex min-h-[42px] items-center rounded-full px-4 text-xs font-semibold text-slate disabled:opacity-60"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingBooking || Boolean(existingBooking)}
                  className="btn-3d inline-flex min-h-[42px] items-center gap-1.5 rounded-full px-5 text-xs font-semibold text-white disabled:opacity-60"
                >
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                  <span>{submittingBooking ? "Confirming…" : "Confirm & Generate Token"}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
