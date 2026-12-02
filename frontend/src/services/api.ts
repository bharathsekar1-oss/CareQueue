import axios from "axios";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export const api = axios.create({
  baseURL: API_BASE,
  timeout: 12000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("cq_access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && original && !original._retry) {
      const refresh = localStorage.getItem("cq_refresh_token");
      if (refresh) {
        original._retry = true;
        try {
          const resp = await axios.post(
            `${API_BASE}/auth/refresh`,
            { refresh_token: refresh },
            { timeout: 12000 }
          );
          localStorage.setItem("cq_access_token", resp.data.access_token);
          localStorage.setItem("cq_refresh_token", resp.data.refresh_token);
          original.headers.Authorization = `Bearer ${resp.data.access_token}`;
          return api(original);
        } catch {
          localStorage.removeItem("cq_access_token");
          localStorage.removeItem("cq_refresh_token");
          localStorage.removeItem("cq_user");
          window.dispatchEvent(new Event("cq:auth-expired"));
        }
      } else {
        localStorage.removeItem("cq_access_token");
        localStorage.removeItem("cq_user");
        window.dispatchEvent(new Event("cq:auth-expired"));
      }
    }
    return Promise.reject(error);
  }
);

export function formatApiError(err: unknown, fallback = "Something went wrong. Please try again."): string {
  if (axios.isAxiosError(err)) {
    if (err.code === "ECONNABORTED" || err.message?.toLowerCase().includes("timeout")) {
      return "Request timed out after 12 seconds. Please check your connection and try again.";
    }
    if (!err.response) {
      return "Unable to reach the CareQueue server. Please verify the backend is running and retry.";
    }
    const detail = (err.response.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (err.response.status === 429) {
      return "Too many requests. Please wait a moment before trying again.";
    }
  }
  return fallback;
}

export function wsQueueUrl(hospitalId: string, departmentId?: string): string {
  const wsBase = import.meta.env.VITE_WS_BASE_URL || "/api/v1/ws";
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const base = wsBase.startsWith("ws") ? wsBase : `${proto}//${window.location.host}${wsBase}`;
  const query = departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : "";
  return `${base}/queues/${hospitalId}${query}`;
}
