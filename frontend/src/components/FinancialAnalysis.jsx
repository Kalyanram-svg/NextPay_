import { Bookmark, BookmarkCheck, CheckCircle2, Info } from "lucide-react";
import { useState } from "react";
import api, { errorMessage } from "../services/api";
import { CHART, RISK_COLORS } from "../utils/format";
import { SimpleBars, TrendLine } from "./charts";
import { Alert, Button, Card, CardHeader, EmptyState } from "./ui";

// NextPay financial analysis (rule-based, from the customer's six stored monthly statements).
// Missing values always show "N/A"; amounts are NT$.
export const naMoney = (v) => (v == null || Number.isNaN(v) ? "N/A" : `NT$ ${Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}`);
export const naPct = (v, d = 1) => (v == null || Number.isNaN(v) ? "N/A" : `${Number(v).toFixed(d)}%`);

export const SEVERITY_STYLE = {
  "Significant Change": "bg-risk-high-soft text-risk-high-ink",
  "Needs Review": "bg-risk-medium-soft text-risk-medium-ink",
  Information: "bg-primary-soft text-primary-dark",
};
const KIND_STYLE = {
  on_time: "bg-risk-low-soft text-risk-low-ink",
  delayed: "bg-risk-high-soft text-risk-high-ink",
  neutral: "bg-canvas text-muted border border-line",
  unknown: "bg-canvas text-muted border border-dashed border-line",
};
const BAND_STYLE = { Low: "text-risk-low", Moderate: "text-primary", High: "text-risk-medium", "Very high": "text-risk-high" };
const PROFILE_STYLE = {
  "Consistent Payer": "bg-risk-low-soft text-risk-low-ink",
  "Occasional Late Payer": "bg-risk-medium-soft text-risk-medium-ink",
  "Repeated Late Payer": "bg-risk-high-soft text-risk-high-ink",
  "High Credit Utilization": "bg-risk-high-soft text-risk-high-ink",
  "Variable Payment Behaviour": "bg-primary-soft text-primary-dark",
  "Insufficient Data": "bg-canvas text-muted border border-line",
};

export function Chip({ className = "", children }) {
  return <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${className}`}>{children}</span>;
}
export const SeverityChip = ({ severity }) => <Chip className={SEVERITY_STYLE[severity]}>{severity}</Chip>;
export const ProfileChip = ({ name }) => <Chip className={PROFILE_STYLE[name] || "bg-canvas text-muted"}>{name}</Chip>;

function Metric({ label, value, sub, valueClass = "" }) {
  return (
    <div className="rounded-[10px] border border-line bg-canvas/60 p-3.5">
      <p className="text-[12px] text-muted">{label}</p>
      <p className={`num mt-1 text-[17px] font-semibold ${valueClass}`}>{value}</p>
      {sub && <p className="mt-0.5 text-[11px] text-muted">{sub}</p>}
    </div>
  );
}

function PeriodNote({ text }) {
  return (
    <p className="flex items-start gap-1.5 px-5 pb-4 text-[12px] text-muted">
      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {text}
    </p>
  );
}

export function FinancialHealth({ a }) {
  const h = a.health;
  const u = a.utilisation;
  return (
    <Card>
      <CardHeader title="Customer Financial Health" subtitle="Summary of the six historical monthly statements (NT$)" />
      <div className="grid gap-3 px-5 pb-4 pt-4 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Credit limit" value={naMoney(h.credit_limit)} />
        <Metric label="Latest bill (September)" value={naMoney(h.latest_bill)} />
        <Metric label="Average monthly bill" value={naMoney(h.average_monthly_bill)} />
        <Metric label="Average monthly payment" value={naMoney(h.average_monthly_payment)} />
        <Metric label="Total payments (6 months)" value={naMoney(h.total_payments)} />
        <Metric label="Latest credit utilisation" value={naPct(u.utilisation_pct)} sub={u.band ? `${u.band} band` : "Not available"}
          valueClass={BAND_STYLE[u.band] || ""} />
        <Metric label="Latest repayment status" value={h.latest_repayment_status?.label ?? "N/A"}
          sub={h.latest_repayment_status?.code != null ? `Status code ${h.latest_repayment_status.code}` : null} />
        <Metric label="Months with payment delays" value={`${h.repayment.delayed_months} of 6`}
          sub={`${h.repayment.on_time_months} documented on time`} />
      </div>
      <div className="px-5 pb-3">
        <Alert tone={h.repayment.delayed_months ? "warning" : "success"}>{h.repayment.summary}</Alert>
      </div>
      {(h.notes || []).map((n) => <PeriodNote key={n} text={n} />)}
      <PeriodNote text={a.period} />
    </Card>
  );
}

export function PaymentTrends({ a }) {
  const t = a.trend;
  const data = t.months.map((m) => ({ month: m.month, Bill: m.bill, Payment: m.payment }));
  const direction = { improving: "Improving", deteriorating: "Deteriorating", stable: "Stable", unknown: "Not enough data" }[t.direction];
  return (
    <Card>
      <CardHeader title="Payment Behaviour Trend" subtitle="April → September (chronological) · amounts in NT$"
        action={<Chip className={t.direction === "deteriorating" ? "bg-risk-high-soft text-risk-high-ink" : t.direction === "improving" ? "bg-risk-low-soft text-risk-low-ink" : "bg-canvas text-muted border border-line"}>{direction}</Chip>} />
      <div className="px-5 pt-4">
        <ol className="grid grid-cols-3 gap-2 sm:grid-cols-6" aria-label="Monthly repayment status">
          {t.months.map((m) => (
            <li key={m.month} className={`rounded-[10px] px-2.5 py-2 text-center ${KIND_STYLE[m.status_kind]}`}>
              <p className="text-[12px] font-semibold">{m.month}</p>
              <p className="mt-0.5 text-[11px] leading-tight">{m.status_label ?? "N/A"}</p>
            </li>
          ))}
        </ol>
        <p className="mt-3 text-[13px] font-medium text-ink">{t.observation}</p>
        <div className="mt-2 grid gap-3 sm:grid-cols-3">
          <Metric label="Delayed months" value={t.delayed_months} sub={t.max_delay ? `Longest delay: ${t.max_delay} month(s)` : null} />
          <Metric label="Documented on-time months" value={t.on_time_months} sub="Status -1 only" />
          <Metric label="Other months" value={t.other_months} sub="Status 0 or -2: no delay, not counted as on time" />
        </div>
      </div>
      <div className="px-3 pt-4">
        <SimpleBars data={data} x="month" bars={[{ key: "Bill", name: "Bill amount", color: CHART.soft }, { key: "Payment", name: "Amount paid", color: CHART.primary }]}
          yFormatter={(v) => (Math.abs(v) >= 1000 ? `${Math.round(v / 1000)}K` : `${v}`)} tipFormatter={naMoney} />
      </div>
      <PeriodNote text={t.rule} />
      <PeriodNote text={t.period} />
    </Card>
  );
}

export function CreditUtilisation({ a }) {
  const u = a.utilisation;
  const data = u.monthly.map((m) => ({ date: m.month, Utilisation: m.utilisation_pct }));
  return (
    <Card>
      <CardHeader title="Credit Utilization" subtitle="Statement balance ÷ credit limit" />
      <div className="grid gap-3 px-5 pt-4 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Latest utilisation" value={naPct(u.utilisation_pct)} sub={u.band ? `${u.band} band` : "Not available"} valueClass={BAND_STYLE[u.band] || ""} />
        <Metric label="Average utilisation (6 months)" value={naPct(u.average_utilisation_pct)} />
        <Metric label="Available headroom" value={naMoney(u.headroom)} sub="Credit limit minus latest positive balance" />
        <Metric label="Trend" value={{ rising: "Rising", falling: "Falling", stable: "Stable" }[u.trend] || "N/A"} />
      </div>
      {u.utilisation_pct != null && (
        <div className="px-5 pt-4">
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-canvas" role="meter" aria-label="Latest credit utilisation"
            aria-valuenow={Math.min(u.utilisation_pct, 100)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full" style={{ width: `${Math.min(u.utilisation_pct, 100)}%`,
              background: u.utilisation_pct > 80 ? RISK_COLORS.High : u.utilisation_pct > 60 ? RISK_COLORS.Medium : CHART.primary }} />
          </div>
          <p className="mt-1 text-[11px] text-muted">Bands: Low ≤30% · Moderate ≤60% · High ≤80% · Very high &gt;80% (illustrative, not a banking standard)</p>
        </div>
      )}
      {u.observation && <p className="px-5 pt-3 text-[13px] font-medium">{u.observation}</p>}
      <div className="px-3 pt-4">
        <TrendLine data={data} lines={[{ key: "Utilisation", name: "Utilisation %" }]} yFormatter={(v) => `${v}%`} />
      </div>
      {u.monthly.some((m) => m.credit_balance) && (
        <PeriodNote text="Negative statement amounts are credit balances (the bank owes the customer); they are shown as 0% utilisation, not as debt." />
      )}
      <PeriodNote text={u.basis} />
    </Card>
  );
}

export function AnomalyList({ flags, onToggle, busyKey, showCustomer = false }) {
  if (!flags.length) {
    return <EmptyState icon={CheckCircle2} title="No unusual financial behaviour detected in the available records." />;
  }
  return (
    <ul className="divide-y divide-line">
      {flags.map((f) => {
        const k = `${f.prediction_id ?? ""}:${f.key}`;
        const reviewed = f.review_status === "Reviewed";
        return (
          <li key={k} className="flex flex-wrap items-start gap-3 px-5 py-3.5">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                {showCustomer && <span className="text-[13px] font-semibold">{f.customer_reference}</span>}
                <span className="text-[13px] font-medium">{f.type_label}</span>
                <SeverityChip severity={f.severity} />
                {f.month && <span className="text-[12px] text-muted">{f.month}</span>}
              </div>
              <p className="mt-1 text-[13px] text-ink">{f.explanation}</p>
              <p className="mt-0.5 text-[12px] text-muted">
                {f.previous_amount != null && <>Previous: {naMoney(f.previous_amount)} · Current: {naMoney(f.current_amount)} · </>}
                Rule: {f.rule}
              </p>
            </div>
            {onToggle && (
              <Button size="sm" variant={reviewed ? "secondary" : "primary"} loading={busyKey === k} onClick={() => onToggle(f)}
                aria-label={`${reviewed ? "Mark as not reviewed" : "Mark as reviewed"}: ${f.type_label}${showCustomer ? ` for ${f.customer_reference}` : ""}`}>
                {reviewed ? "Reviewed ✓" : "Mark reviewed"}
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function useReviewToggle(setFlags) {
  const [busyKey, setBusyKey] = useState("");
  const [error, setError] = useState("");
  const toggle = async (f) => {
    const k = `${f.prediction_id ?? ""}:${f.key}`;
    setBusyKey(k);
    setError("");
    try {
      const reviewed = f.review_status !== "Reviewed";
      const r = await api.put("/financial/anomalies/review", { prediction_id: f.prediction_id, anomaly_key: f.key, reviewed });
      setFlags((list) => list.map((x) => (x.key === f.key && x.prediction_id === f.prediction_id ? { ...x, review_status: r.data.review_status } : x)));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusyKey("");
    }
  };
  return { toggle, busyKey, error, clearError: () => setError("") };
}

export function BehaviourProfile({ a, predictionId }) {
  const [flags, setFlags] = useState(() => a.anomalies.map((f) => ({ ...f, prediction_id: predictionId })));
  const { toggle, busyKey, error, clearError } = useReviewToggle(setFlags);
  const p = a.profile;
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Financial Behaviour Profile" subtitle="One repayment profile plus any extra behaviour tags" />
        <ul className="space-y-3 px-5 pb-4 pt-4">
          {p.labels.map((l) => (
            <li key={l.name} className="flex flex-wrap items-start gap-3">
              <ProfileChip name={l.name} />
              <span className="text-[13px] text-muted">{l.explanation}</span>
            </li>
          ))}
        </ul>
        <PeriodNote text={p.note} />
      </Card>
      <Card>
        <CardHeader title="Financial behaviour anomalies" subtitle="Month-on-month changes in this customer's own records" />
        {error && <div className="px-5 pb-3"><Alert onClose={clearError}>{error}</Alert></div>}
        <AnomalyList flags={flags} onToggle={toggle} busyKey={busyKey} />
        <PeriodNote text="Flags highlight unusual values for review. They are not confirmed fraud and are not banking decisions." />
      </Card>
    </div>
  );
}

export function WatchlistButton({ reference, initial }) {
  const [on, setOn] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toggle = async () => {
    setBusy(true);
    setError("");
    try {
      if (on) await api.delete(`/watchlist/${encodeURIComponent(reference)}`);
      else await api.post("/watchlist", { customer_reference: reference });
      setOn(!on);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" icon={on ? BookmarkCheck : Bookmark} loading={busy} onClick={toggle} aria-pressed={on}
        title={error || undefined}>
        {on ? "On watchlist" : "Add to watchlist"}
      </Button>
      {error && <span role="alert" className="sr-only">{error}</span>}
    </>
  );
}
