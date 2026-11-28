// Side-by-side comparison of two STORED prediction records (no new predictions are made).
import { GitCompare, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorMessage } from "../services/api";
import { BILL_KEYS, MONTHS, PAY_AMT_KEYS, PAY_STATUS_KEYS, displayValue, label } from "../utils/fields";
import { CHART, RISK_COLORS, dateTime, money, pct } from "../utils/format";
import { SimpleBars, TrendLine } from "./charts";
import { Alert, Button, Card, CardHeader, ClassBadge, EmptyState, Input, RiskBadge, Spinner } from "./ui";

const COLORS = [CHART.primary, RISK_COLORS.Medium];
const SHORT = ["Sep", "Aug", "Jul", "Jun", "May", "Apr"];

export function Picker({ slot, value, onPick, exclude, label }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const t = setTimeout(() => {
      api.get("/predictions", { params: { search: q || undefined, page_size: 8 } })
        .then((r) => setItems(r.data.items))
        .catch((e) => setError(errorMessage(e)));
    }, 250);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <div>
      <p className="mb-1.5 text-[13px] font-medium">
        <span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: COLORS[slot] }} />
        {label || `Customer ${slot === 0 ? "A" : "B"}`}
      </p>
      {value ? (
        <div className="flex items-center justify-between rounded-[10px] border border-line px-3 py-2 text-sm">
          <span><b>{value.customer_reference}</b> <span className="text-muted">· {dateTime(value.created_at)}</span></span>
          <button aria-label={`Clear customer ${slot === 0 ? "A" : "B"}`} onClick={() => onPick(null)} className="text-muted hover:text-ink"><X className="h-4 w-4" /></button>
        </div>
      ) : (
        <>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
            <Input aria-label={label ? `Search ${label.toLowerCase()}` : `Search customer ${slot === 0 ? "A" : "B"}`} placeholder="Search by reference…" className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {error && <p className="mt-1 text-xs text-risk-high">{error}</p>}
          <ul className="mt-1 max-h-56 overflow-y-auto rounded-[10px] border border-line">
            {items === null ? <li className="px-3 py-2 text-xs text-muted">Loading…</li>
              : items.filter((i) => i.id !== exclude).length === 0 ? <li className="px-3 py-2 text-xs text-muted">No matching records.</li>
              : items.filter((i) => i.id !== exclude).map((i) => (
                <li key={i.id}>
                  <button onClick={() => onPick(i)} className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[13px] hover:bg-canvas">
                    <span><span className="font-medium">{i.customer_reference}</span> <span className="text-xs text-muted">{dateTime(i.created_at)}</span></span>
                    <span className="num text-xs text-muted">{pct(i.default_probability)}</span>
                  </button>
                </li>
              ))}
          </ul>
        </>
      )}
    </div>
  );
}

function Section({ title, rows, diff }) {
  return (
    <>
      <tr><td colSpan={3} className="bg-canvas/70 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-muted">{title}</td></tr>
      {rows.map(([k, name, a, b]) => {
        const differs = diff.has(k);
        return (
          <tr key={k} className={`border-b border-line ${differs ? "bg-primary-soft/40" : ""}`} data-differs={differs || undefined}>
            <td className="px-4 py-2.5 text-muted">{name}{differs && <span className="ml-2 rounded bg-primary-soft px-1.5 text-[11px] font-medium text-primary">differs</span>}</td>
            <td className="num px-4 py-2.5 font-medium">{a}</td>
            <td className="num px-4 py-2.5 font-medium">{b}</td>
          </tr>
        );
      })}
    </>
  );
}

function ComparisonView({ data }) {
  const [a, b] = data.customers;
  const diff = new Set(data.differences);
  const inp = (k) => [k, label(k), displayValue(k, a.original_input_data[k]), displayValue(k, b.original_input_data[k])];
  const eng = (k) => [k, label(k), displayValue(k, a.engineered_features[k]), displayValue(k, b.engineered_features[k])];
  const total = (p, keys) => keys.reduce((s, k) => s + p.original_input_data[k], 0);
  const ref = (c) => `${c.customer_reference}${c.reference_record.count > 1 ? ` (record ${c.reference_record.index} of ${c.reference_record.count})` : ""}`;

  const repayment = PAY_STATUS_KEYS.map((k, i) => ({ month: SHORT[i], A: a.original_input_data[k], B: b.original_input_data[k] })).reverse();
  const bills = BILL_KEYS.map((k, i) => ({ month: SHORT[i], "A bill": a.original_input_data[k], "B bill": b.original_input_data[k],
    "A paid": a.original_input_data[PAY_AMT_KEYS[i]], "B paid": b.original_input_data[PAY_AMT_KEYS[i]] })).reverse();

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2">
        {[a, b].map((c, i) => (
          <Card key={c.id} className="p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="flex items-center gap-1.5 text-xs text-muted"><span className="h-2.5 w-2.5 rounded-full" style={{ background: COLORS[i] }} />Customer {i ? "B" : "A"}</p>
                <Link to={`/customers/${c.id}`} className="text-[15px] font-semibold text-primary">{ref(c)}</Link>
              </div>
              <RiskBadge risk={c.risk_category} />
            </div>
            <p className="num mt-3 text-3xl font-semibold">{pct(c.default_probability)}</p>
            <dl className="mt-3 grid grid-cols-2 gap-2 text-[13px]">
              <div><dt className="text-muted">Predicted</dt><dd><ClassBadge value={c.predicted_class} /></dd></div>
              <div><dt className="text-muted">Threshold used</dt><dd className="font-medium">{c.threshold_used.toFixed(2)}</dd></div>
              <div><dt className="text-muted">Model</dt><dd className="font-medium">{c.model_name} v{c.model_version_label}</dd></div>
              <div><dt className="text-muted">Predicted on</dt><dd className="font-medium">{dateTime(c.created_at)}</dd></div>
            </dl>
          </Card>
        ))}
      </div>
      <p className="text-[13px] text-muted">
        Probability difference (B − A): <b className="num text-ink">{data.probability_difference >= 0 ? "+" : ""}{(data.probability_difference * 100).toFixed(1)} points</b>.
        {" "}{diff.size} compared fields differ and are highlighted below.
      </p>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Default probability" />
          <div className="p-4">
            <SimpleBars data={[{ name: "A", value: +(a.default_probability * 100).toFixed(1) }, { name: "B", value: +(b.default_probability * 100).toFixed(1) }]}
              x="name" bars={[{ key: "value", name: "Probability %" }]} yFormatter={(v) => `${v}%`} />
          </div>
        </Card>
        <Card>
          <CardHeader title="Repayment behaviour" subtitle="Status by month (−2…−1 paid, 0 revolving, 1+ months late)" />
          <div className="p-4">
            <TrendLine data={repayment} x="month" lines={[{ key: "A", name: "Customer A", color: COLORS[0] }, { key: "B", name: "Customer B", color: COLORS[1] }]} />
          </div>
        </Card>
        <Card>
          <CardHeader title="Bills vs payments" subtitle="NT$ per month" />
          <div className="p-4">
            <SimpleBars data={bills} x="month" yFormatter={(v) => `${Math.round(v / 1000)}K`} bars={[
              { key: "A bill", name: "A bill", color: COLORS[0] }, { key: "A paid", name: "A paid", color: CHART.soft },
              { key: "B bill", name: "B bill", color: COLORS[1] }, { key: "B paid", name: "B paid", color: CHART.soft2 },
            ]} />
          </div>
        </Card>
      </div>
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead>
              <tr className="border-b border-line text-xs uppercase tracking-wide text-muted">
                <th className="px-4 py-2.5 font-medium">Attribute</th>
                <th className="px-4 py-2.5 font-medium">A · {a.customer_reference}</th>
                <th className="px-4 py-2.5 font-medium">B · {b.customer_reference}</th>
              </tr>
            </thead>
            <tbody>
              <Section title="Prediction" diff={diff} rows={[
                ["default_probability", "Default probability", pct(a.default_probability), pct(b.default_probability)],
                ["predicted_class", "Predicted class", a.predicted_class ? "Default" : "No default", b.predicted_class ? "Default" : "No default"],
                ["risk_category", "Risk category", a.risk_category, b.risk_category],
                ["threshold_used", "Threshold used", a.threshold_used.toFixed(2), b.threshold_used.toFixed(2)],
              ]} />
              <Section title="Customer information" diff={diff} rows={["AGE", "EDUCATION", "MARRIAGE", "LIMIT_BAL"].map(inp)} />
              <Section title="Repayment behaviour" diff={diff} rows={[...PAY_STATUS_KEYS.map(inp), ...["NUM_DELAYED_MONTHS", "MAX_REPAY_DELAY", "TOTAL_DELAY_SEVERITY"].map(eng)]} />
              <Section title="Bills (outstanding amounts)" diff={diff} rows={[...BILL_KEYS.map(inp), ...["AVG_BILL_AMT", "MAX_BILL_AMT", "CREDIT_UTIL_RATIO", "AVG_CREDIT_UTIL_RATIO"].map(eng)]} />
              <Section title="Payments" diff={diff} rows={[
                ...PAY_AMT_KEYS.map(inp),
                ["TOTAL_PAY_AMT", label("TOTAL_PAY_AMT"), money(total(a, PAY_AMT_KEYS)), money(total(b, PAY_AMT_KEYS))],
                eng("PAY_TO_BILL_RATIO"),
              ]} />
            </tbody>
          </table>
        </div>
        <p className="border-t border-line px-4 py-3 text-xs text-muted">Values are exactly as stored when each prediction was made. Months: {MONTHS.join(", ")} (most recent first in the table).</p>
      </Card>
    </div>
  );
}

export default function CustomerComparison({ initial = [], onClose }) {
  const [picked, setPicked] = useState([null, null]);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (initial.length === 2) {
      Promise.all(initial.map((id) => api.get(`/predictions/${id}`).then((r) => r.data)))
        .then((rows) => setPicked(rows))
        .catch((e) => setError(errorMessage(e)));
    }
  }, [initial.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setData(null);
    if (!picked[0] || !picked[1]) return;
    setLoading(true);
    setError("");
    api.get("/predictions/compare", { params: { ids: `${picked[0].id},${picked[1].id}` } })
      .then((r) => setData(r.data))
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
  }, [picked[0]?.id, picked[1]?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (i) => (v) => setPicked((p) => (i === 0 ? [v, p[1]] : [p[0], v]));

  return (
    <Card className="mb-6">
      <CardHeader title="Customer comparison" subtitle="Compare two of your stored prediction records side by side"
        action={onClose && <Button variant="ghost" size="sm" onClick={onClose}>Close</Button>} />
      <div className="space-y-6 p-5">
        <div className="grid gap-4 md:grid-cols-2">
          <Picker slot={0} value={picked[0]} onPick={set(0)} exclude={picked[1]?.id} />
          <Picker slot={1} value={picked[1]} onPick={set(1)} exclude={picked[0]?.id} />
        </div>
        {error && <Alert>{error}</Alert>}
        {loading ? <Spinner label="Loading comparison…" /> : data ? <ComparisonView data={data} /> : (
          <EmptyState icon={GitCompare} title="Select two customers to compare"
            description="Search your saved records by reference. If you have no records yet, create a risk assessment first." />
        )}
      </div>
    </Card>
  );
}
