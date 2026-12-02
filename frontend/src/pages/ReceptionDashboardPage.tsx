import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Siren } from "lucide-react";
import { api } from "../services/api";
import { useAuth } from "../contexts/AuthContext";
import { StatusChip } from "../components/StatusChip";
import type { QueueTokenView } from "../types";

export const ReceptionDashboardPage: React.FC = () => {
  const { user } = useAuth();
  const [deptId, setDeptId] = useState("");
  const [walkInName, setWalkInName] = useState("");
  const [walkInPhone, setWalkInPhone] = useState("");
  const [emergencyTarget, setEmergencyTarget] = useState<QueueTokenView | null>(null);
  const [emergencyReason, setEmergencyReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const hospitalQuery = useQuery({
    queryKey: ["rec-hospital", user?.hospital_id],
    queryFn: async () => (await api.get(`/hospitals/${user?.hospital_id}`)).data,
    enabled: Boolean(user?.hospital_id),
  });

  const depts = (hospitalQuery.data?.departments || []) as Array<{ id: string; name: string; code: string; waiting_count: number }>;
  const activeDeptId = deptId || depts[0]?.id || "";

  const queueQuery = useQuery({
    queryKey: ["rec-queue", activeDeptId],
    queryFn: async () => (await api.get(`/queues/departments/${activeDeptId}`)).data as { tokens: QueueTokenView[] },
    enabled: Boolean(activeDeptId),
    refetchInterval: 5000,
  });

  const handleWalkIn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user?.hospital_id || !activeDeptId || walkInName.trim().length < 2) return;
    const { data } = await api.post("/queues/walk-in", {
      hospital_id: user.hospital_id,
      department_id: activeDeptId,
      full_name: walkInName.trim(),
      phone: walkInPhone || undefined,
    });
    setWalkInName("");
    setWalkInPhone("");
    setMsg(`Generated walk-in token ${data.token_number}`);
    await queueQuery.refetch();
  };

  const handleEmergencySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!emergencyTarget || emergencyReason.trim().length < 5) return;
    await api.post(`/queues/tokens/${emergencyTarget.id}/emergency-override`, {
      reason: emergencyReason.trim(),
    });
    setMsg(`Emergency priority recorded for ${emergencyTarget.token_number} (audit logged).`);
    setEmergencyTarget(null);
    setEmergencyReason("");
    await queueQuery.refetch();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate">Reception & Queue Desk</h1>
          <p className="text-sm text-slate-soft">
            Register walk-in patients and manage emergency priority overrides with full audit logging.
          </p>
        </div>
        {user?.hospital_id && (
          <Link
            to={`/display/${user.hospital_id}`}
            className="inline-flex min-h-[40px] items-center rounded-full border border-slate px-4 text-xs font-semibold text-slate hover:bg-chalk-deep"
          >
            Open waiting-room display
          </Link>
        )}
      </div>

      {msg && (
        <div className="rounded-lg border border-stone/40 bg-terracotta-tint px-4 py-2.5 text-sm font-medium text-slate">
          {msg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        <form onSubmit={handleWalkIn} className="space-y-4 card-3d rounded-2xl p-5  lg:col-span-4">
          <h2 className="text-lg font-bold text-slate">Walk-in Token Registration</h2>
          <div>
            <label htmlFor="rec-dept" className="block text-xs font-semibold text-slate-soft">
              Department
            </label>
            <select
              id="rec-dept"
              value={activeDeptId}
              onChange={(e) => setDeptId(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
            >
              {depts.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.waiting_count} waiting)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="walkin-name" className="block text-xs font-semibold text-slate-soft">
              Patient Full Name
            </label>
            <input
              id="walkin-name"
              required
              minLength={2}
              value={walkInName}
              onChange={(e) => setWalkInName(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
            />
          </div>
          <div>
            <label htmlFor="walkin-phone" className="block text-xs font-semibold text-slate-soft">
              Phone (optional)
            </label>
            <input
              id="walkin-phone"
              value={walkInPhone}
              onChange={(e) => setWalkInPhone(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
            />
          </div>
          <button
            type="submit"
            className="inline-flex min-h-[44px] w-full items-center justify-center rounded-full btn-3d px-6 text-sm font-semibold text-white"
          >
            Generate Walk-in Token
          </button>
        </form>

        <section className="card-3d rounded-2xl p-5  lg:col-span-8">
          <h2 className="text-lg font-bold text-slate">Live Department Queue</h2>
          <div className="mt-4 divide-y divide-stone/30">
            {(queueQuery.data?.tokens || []).map((tok) => (
              <div key={tok.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-base font-bold tabular-nums text-slate">{tok.token_number}</span>
                    <StatusChip status={tok.status} priorityLevel={tok.priority_level} showPriorityBadge />
                  </div>
                  <p className="text-xs text-slate-soft">
                    {tok.patient_name || tok.patient_code} · Est: ≈ {Math.round(tok.estimated_wait_minutes || 0)} min
                  </p>
                </div>
                {tok.status === "WAITING" && tok.priority_level !== "EMERGENCY" && (
                  <button
                    type="button"
                    onClick={() => setEmergencyTarget(tok)}
                    className="inline-flex min-h-[38px] items-center gap-1.5 rounded-full border border-priority px-3.5 text-xs font-semibold text-priority hover:bg-terracotta-tint"
                  >
                    <Siren className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Emergency priority</span>
                  </button>
                )}
              </div>
            ))}
            {(queueQuery.data?.tokens || []).length === 0 && (
              <p className="py-6 text-center text-sm text-slate-soft">Queue is currently empty.</p>
            )}
          </div>
        </section>
      </div>

      {emergencyTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="em-dialog-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate/50 p-4"
        >
          <form
            onSubmit={handleEmergencySubmit}
            className="w-full max-w-md space-y-4 rounded-lg border border-priority bg-surface p-6 shadow-lg"
          >
            <h3 id="em-dialog-title" className="text-lg font-bold text-priority">
              Confirm Staff Emergency Override — {emergencyTarget.token_number}
            </h3>
            <p className="text-xs text-slate-soft">
              Staff member ({user?.full_name}) and timestamp will be permanently audit-logged. CareQueue does not perform clinical triage.
            </p>
            <div>
              <label htmlFor="em-reason" className="block text-xs font-semibold text-slate">
                Mandatory Reason (min 5 characters)
              </label>
              <textarea
                id="em-reason"
                required
                minLength={5}
                rows={3}
                value={emergencyReason}
                onChange={(e) => setEmergencyReason(e.target.value)}
                className="mt-1 w-full rounded-md border border-stone/60 bg-chalk p-2.5 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEmergencyTarget(null)}
                className="min-h-[40px] rounded-full border border-stone px-4 text-xs font-semibold text-slate"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="min-h-[40px] rounded-full bg-priority px-5 text-xs font-semibold text-white"
              >
                Confirm Priority Override
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
