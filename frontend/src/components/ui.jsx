// Reusable design-system primitives.
import { AlertCircle, CheckCircle2, Info, Loader2, X } from "lucide-react";
import { useEffect } from "react";

const cx = (...c) => c.filter(Boolean).join(" ");

export function Card({ className, children, ...rest }) {
  return (
    <div className={cx("rounded-[12px] border border-line bg-card shadow-[var(--shadow-card)]", className)} {...rest}>
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, action }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
      <div>
        <h3 className="text-[15px] font-semibold text-ink">{title}</h3>
        {subtitle && <p className="mt-0.5 text-[13px] text-muted">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, description, actions }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight text-ink">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

const BUTTON = {
  primary: "bg-primary text-white hover:bg-primary-dark border-transparent",
  secondary: "bg-card text-ink border-line hover:bg-canvas",
  danger: "bg-card text-risk-high border-line hover:bg-red-50",
  ghost: "bg-transparent text-muted border-transparent hover:bg-canvas hover:text-ink",
};

export function Button({ variant = "primary", size = "md", loading, icon: Icon, className, children, disabled, ...rest }) {
  return (
    <button
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-[10px] border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-55",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-10 px-4 text-sm",
        BUTTON[variant],
        className,
      )}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : Icon && <Icon className="h-4 w-4" />}
      {children}
    </button>
  );
}

export function Field({ label, htmlFor, hint, error, children, className }) {
  return (
    <div className={className}>
      {label && (
        <label htmlFor={htmlFor} className="mb-1.5 block text-[13px] font-medium text-ink">
          {label}
        </label>
      )}
      {children}
      {error ? (
        <p className="mt-1 text-xs text-risk-high" role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="mt-1 text-xs text-muted">{hint}</p>
      )}
    </div>
  );
}

const inputBase =
  "h-10 w-full rounded-[10px] border bg-card px-3 text-sm text-ink placeholder:text-placeholder focus:border-primary focus:outline-none focus:ring-3 focus:ring-primary/15";

export function Input({ error, className, ...rest }) {
  return <input className={cx(inputBase, error ? "border-risk-high" : "border-line", className)} {...rest} />;
}

export function Select({ error, options, placeholder = "Select…", className, ...rest }) {
  return (
    <select className={cx(inputBase, "pr-8", error ? "border-risk-high" : "border-line", className)} {...rest}>
      <option value="">{placeholder}</option>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

const RISK_STYLE = {
  High: "bg-risk-high-soft text-risk-high",
  Medium: "bg-risk-medium-soft text-risk-medium-ink",
  Low: "bg-risk-low-soft text-risk-low",
};

export function RiskBadge({ risk }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold", RISK_STYLE[risk])}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {risk}
    </span>
  );
}

export function ClassBadge({ value }) {
  return value === 1 ? (
    <span className="rounded-md bg-risk-high-soft px-2 py-0.5 text-xs font-medium text-risk-high">Default</span>
  ) : (
    <span className="rounded-md bg-canvas px-2 py-0.5 text-xs font-medium text-muted">No default</span>
  );
}

export function Stat({ label, value, sub, icon: Icon, tone = "primary" }) {
  const tones = { primary: "text-primary bg-primary-soft", high: "text-risk-high bg-risk-high-soft", low: "text-risk-low bg-risk-low-soft", ink: "text-ink bg-canvas" };
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between">
        <p className="text-[13px] font-medium text-muted">{label}</p>
        {Icon && (
          <span className={cx("rounded-lg p-2", tones[tone])}>
            <Icon className="h-4 w-4" />
          </span>
        )}
      </div>
      <p className="num mt-2 text-[26px] font-semibold tracking-tight text-ink">{value}</p>
      {sub && <p className="mt-1 text-xs text-muted">{sub}</p>}
    </Card>
  );
}

export function Spinner({ label = "Loading…" }) {
  return (
    <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted" role="status">
      <Loader2 className="h-5 w-5 animate-spin text-primary" /> {label}
    </div>
  );
}

export function EmptyState({ icon: Icon = Info, title, description, action }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <span className="mb-3 rounded-full bg-canvas p-3 text-muted">
        <Icon className="h-5 w-5" />
      </span>
      <p className="text-sm font-semibold text-ink">{title}</p>
      {description && <p className="mt-1 max-w-sm text-[13px] text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Alert({ tone = "error", children, onClose }) {
  const map = {
    error: ["border-alert-error-line bg-alert-error-bg text-risk-high-ink", AlertCircle],
    success: ["border-alert-success-line bg-alert-success-bg text-risk-low-ink", CheckCircle2],
    info: ["border-alert-info-line bg-primary-soft text-primary-dark", Info],
    warning: ["border-alert-warn-line bg-alert-warn-bg text-alert-warn-ink", AlertCircle],
  };
  const [cls, Icon] = map[tone];
  return (
    <div className={cx("flex items-start gap-2.5 rounded-[10px] border px-3.5 py-3 text-[13px]", cls)} role={tone === "error" ? "alert" : "status"}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="flex-1">{children}</div>
      {onClose && (
        <button onClick={onClose} aria-label="Dismiss" className="opacity-70 hover:opacity-100">
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}

export function Modal({ open, title, children, onClose, footer }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} className="w-full max-w-md rounded-[12px] bg-card shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="border-b border-line px-5 py-4 text-[15px] font-semibold">{title}</div>
        <div className="px-5 py-4 text-sm text-muted">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function ProbabilityBar({ value, threshold }) {
  const color = value >= 0.6 ? "bg-risk-high" : value >= 0.3 ? "bg-risk-medium" : "bg-risk-low";
  return (
    <div className="relative">
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-canvas" role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className={cx("h-full rounded-full transition-[width]", color)} style={{ width: `${value * 100}%` }} />
      </div>
      {threshold != null && (
        <div className="absolute -top-1 h-4.5 w-0.5 bg-ink" style={{ left: `calc(${threshold * 100}% - 1px)` }} title={`Decision threshold ${threshold}`} />
      )}
    </div>
  );
}

export function Table({ columns, rows, rowKey = "id", empty, onRowClick }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13px]">
        <thead>
          <tr className="border-b border-line bg-canvas/60 text-xs uppercase tracking-wide text-muted">
            {columns.map((c) => (
              <th key={c.key} className={cx("px-4 py-2.5 font-medium", c.align === "right" && "text-right", c.className)}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r[rowKey]} onClick={onRowClick ? () => onRowClick(r) : undefined} className={cx("border-b border-line last:border-0", onRowClick && "cursor-pointer hover:bg-canvas/70")}>
              {columns.map((c) => (
                <td key={c.key} className={cx("px-4 py-3 align-middle", c.align === "right" && "num text-right", c.className)}>
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length === 0 && empty}
    </div>
  );
}

export function DateRange({ start, end, onChange }) {
  return (
    <div className="flex items-center gap-2">
      <Input type="date" aria-label="Start date" className="h-9 w-[150px]" value={start} max={end || undefined} onChange={(e) => onChange({ start: e.target.value, end })} />
      <span className="text-xs text-muted">to</span>
      <Input type="date" aria-label="End date" className="h-9 w-[150px]" value={end} min={start || undefined} onChange={(e) => onChange({ start, end: e.target.value })} />
      {(start || end) && (
        <Button variant="ghost" size="sm" onClick={() => onChange({ start: "", end: "" })}>
          Clear
        </Button>
      )}
    </div>
  );
}

export const DISCLAIMER =
  "This prediction is an estimate generated by a machine learning model. It should not be treated as a guarantee or used as the sole basis for financial decisions.";
