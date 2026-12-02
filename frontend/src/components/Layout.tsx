import React from "react";
import { Link, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Globe, LogOut, Menu, X } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { EmergencyBanner } from "./EmergencyBanner";

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { t, i18n } = useTranslation();
  const { user, logout } = useAuth();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = React.useState(false);

  const toggleLanguage = () => {
    const next = i18n.language === "ta" ? "en" : "ta";
    void i18n.changeLanguage(next);
  };

  const navLinks: Array<{ to: string; label: string; show: boolean }> = [
    { to: "/find-care", label: t("nav.findCare"), show: true },
    { to: "/dashboard", label: t("nav.myVisits"), show: user?.role === "patient" },
    { to: "/doctor", label: t("nav.doctor"), show: user?.role === "doctor" || user?.role === "hospital_admin" },
    { to: "/reception", label: t("nav.reception"), show: user?.role === "receptionist" || user?.role === "hospital_admin" },
    { to: "/admin", label: t("nav.admin"), show: user?.role === "hospital_admin" || user?.role === "super_admin" },
    { to: "/super-admin", label: t("nav.chennaiOps"), show: user?.role === "super_admin" },
    { to: "/profile", label: t("nav.profile"), show: Boolean(user) },
  ];

  const isPublicDisplay = location.pathname.startsWith("/display/");
  if (isPublicDisplay) {
    return <main>{children}</main>;
  }

  return (
    <div className="flex min-h-screen flex-col text-slate">
      <EmergencyBanner />

      <header className="sticky top-0 z-30 border-b border-stone/35 bg-surface/85 shadow-[0_6px_20px_-8px_rgba(46,52,64,0.12)] backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <Link to="/" className="group flex items-center gap-2.5 text-lg font-bold tracking-tight text-slate">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate/80 border-b-[3px] bg-gradient-to-b from-[#3b4352] to-slate text-sm font-bold text-white shadow-[0_4px_10px_-2px_rgba(46,52,64,0.45),inset_0_1px_0_rgba(255,255,255,0.2)] transition-transform group-hover:-translate-y-0.5">
              CQ
            </span>
            <span>{t("appName")}</span>
          </Link>

          <nav className="hidden items-center gap-1.5 md:flex" aria-label="Primary navigation">
            {navLinks
              .filter((item) => item.show)
              .map((item) => {
                const active = location.pathname === item.to;
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    className={`rounded-full px-3.5 py-2 text-sm font-semibold transition-all ${
                      active
                        ? "bg-terracotta-tint text-slate shadow-[inset_0_1px_2px_rgba(185,87,47,0.18)] ring-1 ring-terracotta/30"
                        : "text-slate-soft hover:bg-chalk-deep/70 hover:text-slate"
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
          </nav>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={toggleLanguage}
              className="btn-3d-secondary inline-flex min-h-[42px] items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold text-slate"
              aria-label="Switch language"
            >
              <Globe className="h-3.5 w-3.5 text-terracotta" aria-hidden="true" />
              <span>{i18n.language === "ta" ? "EN" : "தமிழ்"}</span>
            </button>

            {user ? (
              <button
                type="button"
                onClick={() => void logout()}
                className="btn-3d-secondary hidden min-h-[42px] items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold text-slate md:inline-flex"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{t("nav.signOut")}</span>
              </button>
            ) : (
              <Link
                to="/login"
                className="btn-3d hidden min-h-[42px] items-center rounded-full px-4 py-1.5 text-xs font-semibold text-white md:inline-flex"
              >
                {t("nav.signIn")}
              </Link>
            )}

            <button
              type="button"
              className="btn-3d-secondary inline-flex min-h-[42px] min-w-[42px] items-center justify-center rounded-full md:hidden"
              onClick={() => setMenuOpen((v) => !v)}
              aria-label="Toggle menu"
              aria-expanded={menuOpen}
            >
              {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {menuOpen && (
          <div className="border-t border-stone/40 bg-surface/95 px-4 py-3 shadow-lg backdrop-blur-md md:hidden">
            <div className="flex flex-col gap-1.5">
              {navLinks
                .filter((i) => i.show)
                .map((item) => (
                  <Link
                    key={item.to}
                    to={item.to}
                    onClick={() => setMenuOpen(false)}
                    className={`rounded-xl px-3.5 py-2.5 text-sm font-medium ${
                      location.pathname === item.to
                        ? "bg-terracotta-tint font-semibold text-slate"
                        : "text-slate hover:bg-chalk-deep"
                    }`}
                  >
                    {item.label}
                  </Link>
                ))}
              {user ? (
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    void logout();
                  }}
                  className="rounded-xl px-3.5 py-2.5 text-left text-sm font-medium text-slate hover:bg-chalk-deep"
                >
                  {t("nav.signOut")}
                </button>
              ) : (
                <Link
                  to="/login"
                  onClick={() => setMenuOpen(false)}
                  className="rounded-xl px-3.5 py-2.5 text-sm font-semibold text-terracotta hover:bg-chalk-deep"
                >
                  {t("nav.signIn")}
                </Link>
              )}
            </div>
          </div>
        )}
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-7">{children}</main>

      <footer className="border-t border-stone/35 bg-surface/90 px-4 py-5 text-xs text-slate-soft backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-col justify-between gap-2 sm:flex-row sm:items-center">
          <p>{t("pilotBanner")}</p>
          <div className="flex items-center gap-4">
            <Link to="/design-system" className="underline hover:text-slate">
              {t("nav.designSystem")}
            </Link>
            <span>© OpenStreetMap contributors</span>
          </div>
        </div>
      </footer>
    </div>
  );
};
