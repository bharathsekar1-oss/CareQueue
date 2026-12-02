import React from "react";
import { StatusChip } from "../components/StatusChip";
import { PALETTE_TOKENS, USED_TEXT_TOKEN_PAIRS, contrastRatio } from "../utils/contrast";

export const DesignSystemPage: React.FC = () => {
  const swatches = [
    { name: "Chalk (60%)", hex: PALETTE_TOKENS.chalk },
    { name: "Slate (25%)", hex: PALETTE_TOKENS.slate },
    { name: "Terracotta (10%)", hex: PALETTE_TOKENS.terracotta },
    { name: "Stone (5% borders)", hex: PALETTE_TOKENS.stone },
  ];

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold text-slate">Slate & Terracotta Design System</h1>
        <p className="mt-1 text-sm text-slate-soft">
          CareQueue visual tokens, status chips, typography, and live WCAG 2.2 AA contrast audit.
        </p>
      </div>

      <section className="grid gap-4 sm:grid-cols-4">
        {swatches.map((s) => (
          <div key={s.name} className="overflow-hidden rounded-lg border border-stone/50 bg-surface shadow-soft">
            <div className="h-20" style={{ backgroundColor: s.hex }} />
            <div className="p-3">
              <p className="text-sm font-bold text-slate">{s.name}</p>
              <p className="text-xs tabular-nums text-slate-soft">{s.hex}</p>
            </div>
          </div>
        ))}
      </section>

      <section className="rounded-lg border border-stone/40 bg-surface p-6 shadow-soft space-y-4">
        <h2 className="text-lg font-bold text-slate">Token Status Chips (Icon + Text)</h2>
        <div className="flex flex-wrap gap-3">
          <StatusChip status="WAITING" />
          <StatusChip status="CALLED" />
          <StatusChip status="IN_CONSULTATION" />
          <StatusChip status="COMPLETED" />
          <StatusChip status="CANCELLED" />
          <StatusChip status="NO_SHOW" />
          <StatusChip status="WAITING" priorityLevel="EMERGENCY" showPriorityBadge />
        </div>
      </section>

      <section className="rounded-lg border border-stone/40 bg-surface p-6 shadow-soft">
        <h2 className="text-lg font-bold text-slate">Contrast Verification</h2>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {USED_TEXT_TOKEN_PAIRS.map((pair) => {
            const ratio = contrastRatio(pair.fg, pair.bg);
            const pass = ratio >= pair.minRatio;
            return (
              <div key={pair.name} className="flex items-center justify-between rounded-md border border-stone/40 px-3 py-2 text-xs">
                <span className="font-medium text-slate">{pair.name}</span>
                <span className={`font-bold tabular-nums ${pass ? "text-success" : "text-priority"}`}>
                  {ratio}:1 ({pass ? "PASS" : "FAIL"})
                </span>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
};
