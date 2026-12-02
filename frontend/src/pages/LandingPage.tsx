import React from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowRight, Clock, MapPin, ShieldCheck } from "lucide-react";
import { QueueLineIllustration } from "../components/Illustration";

export const LandingPage: React.FC = () => {
  const { t } = useTranslation();

  return (
    <div className="space-y-12 py-4">
      <section className="card-3d relative grid items-center gap-8 overflow-hidden rounded-2xl p-6 sm:p-10 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-7">
          <span className="inset-well inline-flex items-center rounded-full px-3.5 py-1 text-xs font-semibold text-slate">
            {t("tagline")}
          </span>
          <h1 className="text-3xl font-bold tracking-tight text-slate sm:text-5xl">
            {t("landingHeadline")}
          </h1>
          <p className="max-w-xl text-base text-slate-soft">{t("landingSub")}</p>

          <div className="flex flex-wrap items-center gap-4 pt-2">
            <Link
              to="/find-care"
              className="btn-3d inline-flex min-h-[48px] items-center gap-2 rounded-full px-7 py-3 text-sm font-semibold text-white"
            >
              <span>{t("findCareCta")}</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <a
              href="#how-it-works"
              className="btn-3d-secondary inline-flex min-h-[46px] items-center rounded-full px-5 py-2 text-sm font-semibold text-slate"
            >
              {t("howItWorks")}
            </a>
          </div>
        </div>
        <div className="flex justify-center lg:col-span-5">
          <QueueLineIllustration />
        </div>
      </section>

      <section id="how-it-works" className="grid gap-6 md:grid-cols-3">
        {[
          {
            Icon: MapPin,
            title: "Chennai-wide discovery",
            body: "Browse hospitals and clinics across Chennai using © OpenStreetMap & Google Maps data. Onboarded hospitals display live queue availability.",
          },
          {
            Icon: Clock,
            title: "Transparent wait estimates",
            body: "Live queue positions and estimated wait ranges update automatically as consultations progress or staff adjust priority.",
          },
          {
            Icon: ShieldCheck,
            title: "Privacy-first by design",
            body: "Your location is used once to sort distance and is never stored or logged. Public screens show token numbers only.",
          },
        ].map((item) => (
          <div key={item.title} className="card-3d-interactive rounded-2xl p-6">
            <div className="icon-pedestal inline-flex h-12 w-12 items-center justify-center rounded-xl">
              <item.Icon className="h-6 w-6 text-terracotta" aria-hidden="true" />
            </div>
            <h2 className="mt-4 text-lg font-bold text-slate">{item.title}</h2>
            <p className="mt-2 text-sm text-slate-soft">{item.body}</p>
          </div>
        ))}
      </section>
    </div>
  );
};
