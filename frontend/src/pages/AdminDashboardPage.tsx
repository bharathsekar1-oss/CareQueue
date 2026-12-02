import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../services/api";
import { useAuth } from "../contexts/AuthContext";

export const AdminDashboardPage: React.FC = () => {
  const { user } = useAuth();
  const [deptName, setDeptName] = useState("");
  const [deptCode, setDeptCode] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const hospitalId = user?.hospital_id;

  const summaryQuery = useQuery({
    queryKey: ["admin-summary", hospitalId],
    queryFn: async () => (await api.get(`/analytics/hospitals/${hospitalId}/summary`)).data,
    enabled: Boolean(hospitalId),
    refetchInterval: 15000,
  });

  const handleCreateDept = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hospitalId) return;
    await api.post(`/hospitals/${hospitalId}/departments`, {
      name: deptName,
      code: deptCode,
      avg_consultation_minutes: 12,
    });
    setDeptName("");
    setDeptCode("");
    setNotice("Department created.");
    await summaryQuery.refetch();
  };

  const handleExportCsv = async () => {
    if (!hospitalId) return;
    const resp = await api.get(`/analytics/hospitals/${hospitalId}/export`, {
      params: { format: "csv" },
      responseType: "blob",
    });
    const url = URL.createObjectURL(resp.data);
    const a = document.createElement("a");
    a.href = url;
    a.download = `carequeue-report-${hospitalId}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!hospitalId) {
    return (
      <div className="card-3d rounded-2xl p-6 text-sm text-slate-soft">
        No hospital tenant assigned to this account. Super Admins can manage Chennai discovery in Chennai Ops.
      </div>
    );
  }

  const s = summaryQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-bold text-slate">Hospital Administration & Analytics</h1>
        <button
          type="button"
          onClick={handleExportCsv}
          className="inline-flex min-h-[44px] items-center rounded-full border border-slate px-5 text-sm font-semibold text-slate hover:bg-chalk-deep"
        >
          Export CSV Report
        </button>
      </div>

      {notice && <div className="rounded-lg bg-terracotta-tint px-4 py-2 text-sm text-slate">{notice}</div>}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Patients Today", value: s?.total_patients_today ?? "—" },
          { label: "Active Queue Count", value: s?.active_queue_count ?? "—" },
          { label: "Avg Estimated Wait", value: s ? `${s.average_estimated_wait_minutes} min` : "—" },
          { label: "Doctors Available", value: s ? `${s.available_doctors} / ${s.total_doctors}` : "—" },
        ].map((kpi) => (
          <div key={kpi.label} className="card-3d rounded-2xl p-5 ">
            <p className="text-xs font-semibold text-slate-soft">{kpi.label}</p>
            <p className="mt-2 text-3xl font-bold tabular-nums text-slate">{kpi.value}</p>
          </div>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <section className="card-3d rounded-2xl p-5  lg:col-span-8">
          <h2 className="text-lg font-bold text-slate">Department Workload</h2>
          <div className="mt-4 h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={s?.department_workload || []}>
                <CartesianGrid stroke="#A9A39A" strokeOpacity={0.3} vertical={false} />
                <XAxis dataKey="department_name" stroke="#4B5566" fontSize={12} />
                <YAxis stroke="#4B5566" fontSize={12} />
                <Tooltip />
                <Bar dataKey="waiting" name="Waiting" fill="#B9572F" radius={[6, 6, 0, 0]} />
                <Bar dataKey="completed" name="Completed" fill="#2E3440" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <form onSubmit={handleCreateDept} className="space-y-4 card-3d rounded-2xl p-5  lg:col-span-4">
          <h2 className="text-lg font-bold text-slate">Add Department</h2>
          <div>
            <label htmlFor="dept-name" className="block text-xs font-semibold text-slate-soft">
              Department Name
            </label>
            <input
              id="dept-name"
              required
              value={deptName}
              onChange={(e) => setDeptName(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
            />
          </div>
          <div>
            <label htmlFor="dept-code" className="block text-xs font-semibold text-slate-soft">
              Short Code (e.g. ORT)
            </label>
            <input
              id="dept-code"
              required
              maxLength={10}
              value={deptCode}
              onChange={(e) => setDeptCode(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm uppercase"
            />
          </div>
          <button
            type="submit"
            className="inline-flex min-h-[44px] w-full items-center justify-center rounded-full btn-3d px-6 text-sm font-semibold text-white"
          >
            Create Department
          </button>
        </form>
      </div>
    </div>
  );
};
