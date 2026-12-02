import React from "react";
import { PhoneCall } from "lucide-react";
import { useTranslation } from "react-i18next";

export const EmergencyBanner: React.FC = () => {
  const { t } = useTranslation();
  return (
    <div
      role="region"
      aria-label="Emergency notice"
      className="border-b border-stone/40 bg-terracotta-tint px-4 py-2.5 text-sm text-slate"
    >
      <div className="mx-auto flex max-w-6xl items-center gap-2.5">
        <PhoneCall className="h-4 w-4 shrink-0 text-terracotta" aria-hidden="true" />
        <p className="font-medium">{t("emergencyBanner")}</p>
      </div>
    </div>
  );
};
