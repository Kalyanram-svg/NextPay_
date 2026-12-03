import axios from "axios";

export const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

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
  // Every GET carries the browser time zone; endpoints that don't use it ignore it.
  if ((config.method || "get").toLowerCase() === "get") {
    config.params = { tz: BROWSER_TZ, ...(config.params || {}) };
  }
  return config;
});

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

/** Download a binary/CSV endpoint from the API. */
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
