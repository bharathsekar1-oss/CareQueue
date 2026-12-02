import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import { useAuth } from "../contexts/AuthContext";
import { StatusChip } from "../components/StatusChip";
import type { QueueTokenView } from "../types";

export const DoctorDashboardPage: React.FC = () => {
  const { user } = useAuth();
  const [selectedDeptId, setSelectedDeptId] = useState<string>("");
  const [availability, setAvailability] = useState("AVAILABLE");
  const [statusReason, setStatusReason] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const hospitalQuery = useQuery({
    queryKey: ["doc-hospital", user?.hospital_id],
    queryFn: async () => (await api.get(`/hospitals/${user?.hospital_id}`)).data,
    enabled: Boolean(user?.hospital_id),
  });

  const depts = (hospitalQuery.data?.departments || []) as Array<{ id: string; name: string; code: string }>;
  const activeDeptId = selectedDeptId || depts[0]?.id || "";

  const queueQuery = useQuery({
    queryKey: ["dept-queue", activeDeptId],
    queryFn: async () =>
      (await api.get(`/queues/departments/${activeDeptId}`)).data as { tokens: QueueTokenView[]; department_name: string },
    enabled: Boolean(activeDeptId),
    refetchInterval: 5000,
  });

  const handleCallNext = async () => {
    setFeedback(null);
    try {
      const { data } = await api.post(`/queues/departments/${activeDeptId}/call-next`);
      setFeedback(`Called ${data.token_number}`);
      await queueQuery.refetch();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setFeedback(msg || "No waiting patients.");
    }
  };

  const handleTransition = async (tokenId: string, action: "start" | "complete" | "no-show") => {
    await api.post(`/queues/tokens/${tokenId}/${action}`);
    await queueQuery.refetch();
  };

  const handleAvailability = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.patch("/doctors/me/availability", {
      availability_status: availability,
      status_reason: statusReason || null,
    });
    setFeedback(`Availability updated to ${availability}`);
  };

  const tokens = queueQuery.data?.tokens || [];
  const waitingCount = tokens.filter((t) => t.status === "WAITING").length;
  const activeCount = tokens.filter((t) => t.status === "CALLED" || t.status === "IN_CONSULTATION").length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate">Doctor Consultation Desk</h1>
          <p className="text-sm text-slate-soft">Welcome, {user?.full_name}</p>
        </div>
        <button
          type="button"
          disabled={!activeDeptId}
          onClick={handleCallNext}
          className="inline-flex min-h-[48px] items-center rounded-full btn-3d px-7 text-sm font-semibold text-white disabled:opacity-50"
        >
          Call next patient
        </button>
      </div>

      {feedback && (
        <div className="rounded-lg border border-stone/40 bg-terracotta-tint px-4 py-2.5 text-sm font-medium text-slate">
          {feedback}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        <div className="card-3d rounded-2xl p-4 ">
          <p className="text-xs text-slate-soft">Waiting in Department</p>
          <p className="mt-1 text-3xl font-bold tabular-nums text-slate">{waitingCount}</p>
        </div>
        <div className="card-3d rounded-2xl p-4 ">
          <p className="text-xs text-slate-soft">Called / In Consultation</p>
          <p className="mt-1 text-3xl font-bold tabular-nums text-slate">{activeCount}</p>
        </div>
        <form onSubmit={handleAvailability} className="card-3d rounded-2xl p-4  space-y-2">
          <label htmlFor="doc-avail" className="block text-xs font-semibold text-slate-soft">
            My Availability
          </label>
          <div className="flex gap-2">
            <select
              id="doc-avail"
              value={availability}
              onChange={(e) => setAvailability(e.target.value)}
              className="min-h-[40px] flex-1 rounded-md border border-stone/60 bg-chalk px-2.5 text-xs"
            >
              <option value="AVAILABLE">Available</option>
              <option value="ON_BREAK">On Break</option>
              <option value="UNAVAILABLE">Unavailable</option>
            </select>
            <button
              type="submit"
              className="rounded-full border border-slate px-3.5 text-xs font-semibold text-slate hover:bg-chalk-deep"
            >
              Update
            </button>
          </div>
          <input
            type="text"
            placeholder="Optional break/status reason"
            value={statusReason}
            onChange={(e) => setStatusReason(e.target.value)}
            className="w-full rounded-md border border-stone/60 bg-chalk px-2.5 py-1.5 text-xs"
          />
        </form>
      </div>

      <div className="card-3d rounded-2xl p-5 ">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-bold text-slate">Department Queue</h2>
          <select
            aria-label="Select department"
            value={activeDeptId}
            onChange={(e) => setSelectedDeptId(e.target.value)}
            className="min-h-[40px] rounded-md border border-stone/60 bg-chalk px-3 text-sm"
          >
            {depts.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} ({d.code})
              </option>
            ))}
          </select>
        </div>

        {tokens.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-soft">No active patients in this queue.</p>
        ) : (
          <div className="divide-y divide-stone/30">
            {tokens.map((tok) => (
              <div key={tok.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <div className="flex items-center gap-2.5">
                    <span className="text-lg font-bold tabular-nums text-slate">{tok.token_number}</span>
                    <StatusChip status={tok.status} priorityLevel={tok.priority_level} showPriorityBadge />
                  </div>
                  <p className="text-xs text-slate-soft">
                    {tok.patient_name || tok.patient_code} · Est. wait: ≈ {Math.round(tok.estimated_wait_minutes || 0)} min
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {tok.status === "CALLED" && (
                    <>
                      <button
                        type="button"
                        onClick={() => void handleTransition(tok.id, "start")}
                        className="min-h-[38px] rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
                      >
                        Start consultation
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleTransition(tok.id, "no-show")}
                        className="min-h-[38px] rounded-full border border-warning px-3 text-xs font-semibold text-warning"
                      >
                        No show
                      </button>
                    </>
                  )}
                  {tok.status === "IN_CONSULTATION" && (
                    <button
                      type="button"
                      onClick={() => void handleTransition(tok.id, "complete")}
                      className="min-h-[38px] rounded-full border border-success bg-success px-4 text-xs font-semibold text-white"
                    >
                      Complete consultation
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
