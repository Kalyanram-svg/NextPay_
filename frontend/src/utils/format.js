export const pct = (v, digits = 1) => (v == null || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(digits)}%`);
export const money = (v) => (v == null ? "—" : `NT$ ${Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}`);
export const num = (v, digits = 0) =>
  v == null ? "—" : Number(v).toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
export const dateTime = (v) =>
  v ? new Date(v).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
export const dateOnly = (v) => (v ? new Date(v).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "—");

// CSS variables, so charts follow the light/dark theme automatically.
export const RISK_COLORS = { Low: "var(--color-risk-low)", Medium: "var(--color-risk-medium)", High: "var(--color-risk-high)" };
export const CHART = {
  primary: "var(--color-primary)", soft: "var(--color-chart-soft)", soft2: "var(--color-chart-soft-2)", ink: "var(--color-ink)",
  muted: "var(--color-muted)", grid: "var(--color-line)", cursor: "var(--color-canvas)", card: "var(--color-card)",
};
