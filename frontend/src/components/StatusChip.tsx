import React from "react";
import { Bell, Check, Clock, Siren, Stethoscope, UserMinus, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { TokenStatus } from "../types";

interface StatusChipProps {
  status: TokenStatus;
  priorityLevel?: "NORMAL" | "EMERGENCY";
  showPriorityBadge?: boolean;
}

export const StatusChip: React.FC<StatusChipProps> = ({
  status,
  priorityLevel = "NORMAL",
  showPriorityBadge = false,
}) => {
  const { t } = useTranslation();

  const styles: Record<TokenStatus, { cls: string; Icon: React.FC<{ className?: string }> }> = {
    BOOKED: {
      cls: "bg-amber-50 text-amber-900 border border-amber-300",
      Icon: Clock,
    },
    CHECKED_IN: {
      cls: "bg-emerald-50 text-emerald-900 border border-emerald-300",
      Icon: Check,
    },
    WAITING: {
      cls: "bg-chalk-deep text-slate border border-stone/40",
      Icon: Clock,
    },
    CALLED: {
      cls: "bg-terracotta text-white border border-terracotta animate-pulse",
      Icon: Bell,
    },
    IN_CONSULTATION: {
      cls: "bg-success text-white border border-success",
      Icon: Stethoscope,
    },
    COMPLETED: {
      cls: "bg-surface text-slate border border-stone",
      Icon: Check,
    },
    CANCELLED: {
      cls: "bg-surface text-slate-soft border border-stone line-through",
      Icon: X,
    },
    NO_SHOW: {
      cls: "bg-surface text-warning border border-warning",
      Icon: UserMinus,
    },
  };

  const cfg = styles[status] || styles.WAITING;
  const Icon = cfg.Icon;

  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span
        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold tracking-wide ${cfg.cls}`}
      >
        <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{t(`statuses.${status}`, status)}</span>
      </span>
      {showPriorityBadge && priorityLevel === "EMERGENCY" && (
        <span className="inline-flex items-center gap-1 rounded-full bg-priority px-2.5 py-1 text-xs font-semibold text-white">
          <Siren className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>Priority</span>
        </span>
      )}
    </span>
  );
};
