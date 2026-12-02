import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../contexts/AuthContext";
import { formatApiError } from "../services/api";
import type { UserRole } from "../types";

function routeForRole(role: UserRole): string {
  switch (role) {
    case "doctor":
      return "/doctor";
    case "receptionist":
      return "/reception";
    case "hospital_admin":
      return "/admin";
    case "super_admin":
      return "/super-admin";
    default:
      return "/dashboard";
  }
}

export const LoginPage: React.FC = () => {
  const { t } = useTranslation();
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.includes("@") || !password) {
      setError("Please enter a valid email and password.");
      return;
    }
    try {
      setBusy(true);
      const u = await login(email, password);
      navigate(routeForRole(u.role));
    } catch (err: unknown) {
      setError(formatApiError(err, "Sign in failed."));
    } finally {
      setBusy(false);
    }
  };

  const fillDemoPatient = () => {
    setEmail("patient@demo.carequeue.local");
    setPassword("DemoPatient#2026");
    setError(null);
  };

  return (
    <div className="card-3d mx-auto max-w-md rounded-2xl p-6 sm:p-8">
      <h1 className="text-2xl font-bold text-slate">{t("auth.loginTitle")}</h1>
      <form onSubmit={onSubmit} className="mt-5 space-y-4" noValidate>
        <div>
          <label htmlFor="login-email" className="block text-xs font-semibold text-slate-soft">
            {t("auth.email")}
          </label>
          <input
            id="login-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
          />
        </div>
        <div>
          <label htmlFor="login-password" className="block text-xs font-semibold text-slate-soft">
            {t("auth.password")}
          </label>
          <input
            id="login-password"
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm text-slate"
          />
        </div>
        {error && (
          <p role="alert" className="text-sm font-medium text-priority">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="btn-3d inline-flex min-h-[44px] w-full items-center justify-center rounded-full px-6 text-sm font-semibold text-white disabled:opacity-60"
        >
          {busy ? "Signing in…" : t("nav.signIn")}
        </button>
      </form>
      <div className="mt-4 rounded-md border border-amber-300/60 bg-amber-50/70 p-3 text-xs text-slate">
        <p className="font-semibold">Demo Mode Test Account</p>
        <p className="mt-0.5 text-slate-soft">Patient: patient@demo.carequeue.local / DemoPatient#2026</p>
        <button
          type="button"
          onClick={fillDemoPatient}
          className="mt-2 inline-flex min-h-[32px] items-center rounded-full border border-amber-500 bg-white px-3 text-xs font-semibold text-amber-900 hover:bg-amber-100"
        >
          Use Demo Patient Credentials
        </button>
      </div>
      <p className="mt-4 text-sm text-slate-soft">
        New patient?{" "}
        <Link to="/register" className="font-semibold text-slate underline">
          Create an account
        </Link>
      </p>
    </div>
  );
};

export const RegisterPage: React.FC = () => {
  const { t, i18n } = useTranslation();
  const { register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [homeLocality, setHomeLocality] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (fullName.trim().length < 2) {
      setError("Full name must be at least 2 characters.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (!consent) {
      setError("Please accept the Privacy Notice to continue.");
      return;
    }
    try {
      setBusy(true);
      await register({
        email,
        password,
        full_name: fullName,
        home_locality: homeLocality || undefined,
        preferred_language: i18n.language === "ta" ? "ta" : "en",
        consent_accepted: consent,
      });
      navigate("/find-care");
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || "Registration failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card-3d mx-auto max-w-md rounded-2xl p-6 sm:p-8">
      <h1 className="text-2xl font-bold text-slate">{t("auth.registerTitle")}</h1>
      <form onSubmit={onSubmit} className="mt-5 space-y-4" noValidate>
        <div>
          <label htmlFor="reg-name" className="block text-xs font-semibold text-slate-soft">
            {t("auth.fullName")}
          </label>
          <input
            id="reg-name"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
          />
        </div>
        <div>
          <label htmlFor="reg-email" className="block text-xs font-semibold text-slate-soft">
            {t("auth.email")}
          </label>
          <input
            id="reg-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
          />
        </div>
        <div>
          <label htmlFor="reg-pwd" className="block text-xs font-semibold text-slate-soft">
            {t("auth.password")} (8+ chars)
          </label>
          <input
            id="reg-pwd"
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
          />
        </div>
        <div>
          <label htmlFor="reg-loc" className="block text-xs font-semibold text-slate-soft">
            {t("auth.homeLocality")}
          </label>
          <input
            id="reg-loc"
            value={homeLocality}
            onChange={(e) => setHomeLocality(e.target.value)}
            className="mt-1 min-h-[44px] w-full rounded-md border border-stone/60 bg-chalk px-3 text-sm"
          />
        </div>
        <label className="flex items-start gap-2.5 text-xs text-slate-soft">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-terracotta"
          />
          <span>{t("auth.consentLabel")}</span>
        </label>
        {error && (
          <p role="alert" className="text-sm font-medium text-priority">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="btn-3d inline-flex min-h-[44px] w-full items-center justify-center rounded-full px-6 text-sm font-semibold text-white disabled:opacity-60"
        >
          {busy ? "Creating account…" : "Create account"}
        </button>
      </form>
    </div>
  );
};
