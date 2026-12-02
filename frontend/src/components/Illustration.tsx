import React from "react";

export const QueueLineIllustration: React.FC = () => (
  <div className="perspective-stage relative mx-auto w-full max-w-md py-4" aria-hidden="true">
    {/* Ambient 3D backdrop glow */}
    <div className="pointer-events-none absolute -inset-4 rounded-3xl bg-gradient-to-br from-terracotta/15 via-transparent to-slate/10 blur-2xl" />

    {/* Back stacked 3D layer */}
    <div className="absolute inset-x-6 top-2 h-full rounded-2xl border border-stone/30 bg-chalk-deep/80 shadow-md" />

    {/* Main 3D tilted clinical queue card */}
    <div className="tilt-card-3d card-3d relative rounded-2xl p-5">
      <div className="flex items-center justify-between border-b border-stone/30 pb-3.5">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-2.5 w-2.5 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.75)]" />
          <span className="text-xs font-bold uppercase tracking-wider text-slate-soft">
            Live Queue · Cardiology
          </span>
        </div>
        <span className="rounded-full bg-terracotta-tint px-2.5 py-0.5 text-[11px] font-bold text-terracotta">
          ACTIVE
        </span>
      </div>

      <div className="mt-4 grid grid-cols-12 items-center gap-4">
        {/* Embossed 3D Token Well */}
        <div className="inset-well col-span-5 rounded-xl p-3 text-center">
          <p className="text-[10px] font-bold uppercase tracking-wider text-slate-soft">Now Serving</p>
          <p className="mt-0.5 font-mono text-2xl font-bold tracking-tight text-slate">A-014</p>
        </div>

        <div className="col-span-7 space-y-2.5">
          <div>
            <div className="flex justify-between text-[11px] font-semibold text-slate-soft">
              <span>Queue Progress</span>
              <span className="text-slate">3 ahead</span>
            </div>
            <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-chalk-deep shadow-inner">
              <div className="h-full w-3/4 rounded-full bg-gradient-to-r from-terracotta to-[#d6734a]" />
            </div>
          </div>
          <div className="flex items-center justify-between rounded-lg bg-chalk px-2.5 py-1.5 text-xs">
            <span className="text-slate-soft">Est. Wait</span>
            <span className="font-bold tabular-nums text-slate">≈ 18–26 min</span>
          </div>
        </div>
      </div>

      {/* 3D Queue Timeline */}
      <div className="mt-5 flex items-center justify-between px-2">
        {["A-012", "A-013", "A-014", "You"].map((label, idx) => {
          const isCurrent = idx === 2;
          const isYou = idx === 3;
          return (
            <div key={label} className="flex flex-col items-center gap-1.5">
              <span
                className={`flex h-7 w-7 items-center justify-center rounded-full text-[10px] font-bold shadow-sm ${
                  isCurrent
                    ? "bg-terracotta text-white ring-4 ring-terracotta/20"
                    : isYou
                    ? "border-2 border-dashed border-terracotta bg-terracotta-tint text-terracotta"
                    : "bg-slate text-white"
                }`}
              >
                {idx + 1}
              </span>
              <span className="text-[10px] font-semibold text-slate-soft">{label}</span>
            </div>
          );
        })}
      </div>
    </div>
  </div>
);
