import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api";

export const SuperAdminPage: React.FC = () => {
  const [etlMsg, setEtlMsg] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const coverageQuery = useQuery({
    queryKey: ["chennai-coverage"],
    queryFn: async () => (await api.get("/analytics/coverage")).data,
  });

  const runsQuery = useQuery({
    queryKey: ["etl-runs"],
    queryFn: async () => (await api.get("/admin/etl/runs")).data,
  });

  const handleRunEtl = async () => {
    setEtlMsg(null);
    setRunning(true);
    try {
      const { data } = await api.post("/admin/etl/run", null, { params: { mode: "bbox" } });
      setEtlMsg(`Overpass ETL finished: inserted ${data.counts?.inserted ?? 0}, updated ${data.counts?.updated ?? 0}`);
      await coverageQuery.refetch();
      await runsQuery.refetch();
    } catch {
      setEtlMsg("Overpass ETL failed or rate-limited; existing directory data preserved.");
    } finally {
      setRunning(false);
    }
  };

  const c = coverageQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate">Chennai Super Admin Operations</h1>
          <p className="text-sm text-slate-soft">OpenStreetMap Overpass coverage, onboarding funnel, and ETL runs.</p>
        </div>
        <button
          type="button"
          disabled={running}
          onClick={handleRunEtl}
          className="inline-flex min-h-[44px] items-center rounded-full btn-3d px-6 text-sm font-semibold text-white disabled:opacity-60"
        >
          {running ? "Running Overpass ETL…" : "Run Chennai Overpass ETL"}
        </button>
      </div>

      {etlMsg && <div className="rounded-lg bg-terracotta-tint px-4 py-2.5 text-sm text-slate">{etlMsg}</div>}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Facilities", value: c?.total_facilities ?? "—" },
          { label: "Onboarded", value: c ? `${c.onboarded} (${c.pct_onboarded}%)` : "—" },
          { label: "Claimed Pending", value: c?.claimed ?? "—" },
          { label: "With Phone Tagged", value: c ? `${c.pct_with_phone}%` : "—" },
        ].map((card) => (
          <div key={card.label} className="card-3d rounded-2xl p-5 ">
            <p className="text-xs font-semibold text-slate-soft">{card.label}</p>
            <p className="mt-2 text-2xl font-bold tabular-nums text-slate">{card.value}</p>
          </div>
        ))}
      </div>

      <section className="card-3d rounded-2xl p-5 ">
        <h2 className="text-lg font-bold text-slate">Recent ETL Runs</h2>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-stone/40 text-xs text-slate-soft">
                <th className="py-2">Started</th>
                <th className="py-2">Status</th>
                <th className="py-2">Counts</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone/30">
              {(runsQuery.data?.runs || []).map((r: { id: string; started_at: string; status: string; counts: Record<string, number> }) => (
                <tr key={r.id}>
                  <td className="py-2">{new Date(r.started_at).toLocaleString()}</td>
                  <td className="py-2 font-semibold">{r.status}</td>
                  <td className="py-2 text-xs text-slate-soft">{JSON.stringify(r.counts)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
