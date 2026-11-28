import axios from "axios";

export const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const TOKEN_KEY = "creditshield_token"; // Keep the existing key so prior local sessions are not silently discarded.
const DEMO_SESSION_KEY = "nextpay_demo_session";

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  isDemo: () => sessionStorage.getItem(DEMO_SESSION_KEY) === "1",
  set: (t, isDemo = false) => {
    sessionStorage.setItem(TOKEN_KEY, t);
    if (isDemo) sessionStorage.setItem(DEMO_SESSION_KEY, "1");
    else sessionStorage.removeItem(DEMO_SESSION_KEY);
  },
  clear: () => {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(DEMO_SESSION_KEY);
  },
};

const api = axios.create({ baseURL: `${API_URL}/api`, timeout: 120000 });

/** Browser IANA time zone, used by the backend for calendar boundaries. */
export const BROWSER_TZ = (() => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata";
  } catch {
    return "Asia/Kolkata";
  }
})();

api.interceptors.request.use((config) => {
  const token = tokenStore.get();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  // Every GET carries the browser time zone; endpoints that don't use it ignore it.
  if ((config.method || "get").toLowerCase() === "get") config.params = { tz: BROWSER_TZ, ...(config.params || {}) };
  return config;
});

api.interceptors.response.use(
  (res) => res,
  (error) => {
    const url = error.config?.url || "";
    if (error.response?.status === 401 && !url.startsWith("/auth/login")) {
      tokenStore.clear();
      window.dispatchEvent(new CustomEvent("auth:expired"));
    }
    return Promise.reject(error);
  },
);

/** Human-readable message from a FastAPI error response. */
export function errorMessage(error, fallback = "Something went wrong. Please try again.") {
  const detail = error?.response?.data?.detail;
  if (!error?.response) return "Cannot reach the NextPay API. Is the backend running?";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const field = d.loc?.filter((l) => l !== "body").join(".");
        const msg = (d.msg || "").replace(/^Value error, /, "");
        return field ? `${field}: ${msg}` : msg;
      })
      .join(" · ");
  }
  return fallback;
}

/** Download a binary/CSV endpoint through the authenticated client. */
export async function downloadFile(path, filename, params) {
  const res = await api.get(path, { params, responseType: "blob" });
  const disposition = res.headers["content-disposition"] || "";
  const match = disposition.match(/filename="([^"]+)"/);
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = match ? match[1] : filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export default api;
