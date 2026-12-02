import React from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../services/api";

export const PublicDisplayPage: React.FC = () => {
  const { hospitalId } = useParams<{ hospitalId: string }>();
  const { i18n } = useTranslation();

  const query = useQuery({
    queryKey: ["public-display", hospitalId],
    queryFn: async () => (await api.get(`/queues/public/${hospitalId}`)).data,
    enabled: Boolean(hospitalId),
    refetchInterval: 5000,
  });

  const data = query.data;

  return (
    <div className="min-h-screen bg-slate p-6 text-white sm:p-10">
      <div className="mx-auto max-w-6xl space-y-8">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-stone/40 pb-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-chalk-deep">
              CareQueue Waiting-Room Display
            </p>
            <h1 className="mt-1 text-3xl font-bold">{data?.hospital_name || "Loading…"}</h1>
          </div>
          <button
            type="button"
            onClick={() => void i18n.changeLanguage(i18n.language === "ta" ? "en" : "ta")}
            className="rounded-full border border-stone px-4 py-2 text-xs font-semibold text-white"
          >
            {i18n.language === "ta" ? "EN" : "தமிழ்"}
          </button>
        </header>

        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-chalk-deep">
            {i18n.language === "ta" ? "தற்போது அழைக்கப்படும் டோக்கன்கள்" : "Now Serving"}
          </h2>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {(data?.now_serving || []).map(
              (item: { token_number: string; department_name: string; department_name_ta?: string; status: string }) => (
                <div key={item.token_number} className="rounded-lg bg-terracotta p-6 text-white shadow">
                  <p className="text-5xl font-bold tabular-nums">{item.token_number}</p>
                  <p className="mt-2 text-sm font-semibold">
                    {i18n.language === "ta" && item.department_name_ta ? item.department_name_ta : item.department_name}
                  </p>
                </div>
              )
            )}
            {(data?.now_serving || []).length === 0 && (
              <p className="text-sm text-chalk-deep">No tokens currently called.</p>
            )}
          </div>
        </section>

        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-chalk-deep">
            {i18n.language === "ta" ? "அடுத்து வருபவர்கள்" : "Up Next"}
          </h2>
          <div className="mt-4 grid gap-3 sm:grid-cols-4">
            {(data?.up_next || []).map((item: { token_number: string; department_code: string }) => (
              <div key={item.token_number} className="rounded-lg border border-stone/40 bg-surface p-4 text-slate">
                <p className="text-2xl font-bold tabular-nums">{item.token_number}</p>
                <p className="text-xs text-slate-soft">{item.department_code}</p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
};
