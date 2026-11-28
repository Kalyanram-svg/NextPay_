import { BarChart3, Database } from "lucide-react";
import { useState } from "react";
import { RiskBars, SimpleBars, TrendLine } from "../components/charts";
import DatePresets, { EMPTY_RANGE, rangeParams } from "../components/DatePresets";
import NoPredictionsYet, { useHasPredictions } from "../components/NoPredictionsYet";
import { Alert, Card, CardHeader, EmptyState, PageHeader, Spinner, Stat, Table } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { label } from "../utils/fields";
import { CHART, RISK_COLORS, dateOnly, num, pct } from "../utils/format";

const TABS = [
  { id: "risk", label: "Customer risk" },
  { id: "behaviour", label: "Financial behaviour" },
  { id: "historical", label: "Historical dataset" },
];

function ChartCard({ title, subtitle, children, className }) {
  return (
    <Card className={className}>
      <CardHeader title={title} subtitle={subtitle} />
      <div className="p-4">{children}</div>
    </Card>
  );
}

const defaultSplit = (rows) => rows.map((r) => ({ ...r, no_default: r.count - r.predicted_default }));
const splitBars = [
  { key: "no_default", name: "Predicted no default", color: CHART.soft, stack: "s" },
  { key: "predicted_default", name: "Predicted default", color: RISK_COLORS.High, stack: "s" },
];

function Change({ value, inverse }) {
  if (value == null) return null;
  const up = value > 0;
  const bad = inverse ? !up : up;
  return <span className={value === 0 ? "text-muted" : bad ? "text-risk-high" : "text-risk-low"}>{up ? "▲" : value < 0 ? "▼" : "•"} {pct(Math.abs(value))} vs previous</span>;
}

function PeriodSummary({ range }) {
  const { data, error } = useApi("/analytics/period-comparison", range);
  if (error) return <Alert>{error}</Alert>;
  if (!data) return null;
  const c = data.current, p = data.previous, ch = data.change || {};
  const prevLine = p ? `Previous ${dateOnly(data.previous_range.start)} – ${dateOnly(data.previous_range.end)}: ` : "";
  return (
    <div className="mb-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Predictions" value={c.total} sub={p ? <><Change value={ch.total} inverse /> <span className="block">{prevLine}{p.total}</span></> : data.note} />
        <Stat label="Default predicted" value={pct(c.default_rate)} tone="high" sub={p ? `${prevLine}${pct(p.default_rate)}` : `${c.predicted_default} customers`} />
        <Stat label="No default predicted" value={pct(c.no_default_rate)} tone="low" sub={p ? `${prevLine}${pct(p.no_default_rate)}` : `${c.predicted_non_default} customers`} />
        <Stat label="Average probability" value={pct(c.average_probability)} tone="ink" sub={p ? <Change value={ch.average_probability} /> : " "} />
      </div>
    </div>
  );
}

// v1.2 Actual Outcome Tracking summary. Accuracy uses verified records only (pending excluded).
function OutcomeSummary({ range }) {
  const { data, error } = useApi("/analytics/outcomes", range);
  if (error) return <Alert>{error}</Alert>;
  if (!data) return null;
  const items = [
    ["Verified predictions", data.verified], ["Correctly predicted", data.correct], ["Incorrectly predicted", data.incorrect],
    ["Actual defaults", data.actual_defaults], ["Successful payments", data.successful_payments], ["Pending outcomes", data.pending],
  ];
  return (
    <Card className="mb-6" data-testid="outcome-summary">
      <CardHeader title="Actual outcome tracking" subtitle="Predicted vs actual outcomes recorded by you. Pending records are excluded from accuracy." />
      <div className="grid grid-cols-2 gap-4 p-5 sm:grid-cols-4 xl:grid-cols-7">
        <div>
          <p className="text-xs text-muted">Accuracy on verified records</p>
          <p className="num mt-0.5 text-xl font-semibold">{data.verified_accuracy == null ? "—" : pct(data.verified_accuracy)}</p>
        </div>
        {items.map(([l, v]) => <div key={l}><p className="text-xs text-muted">{l}</p><p className="num mt-0.5 text-xl font-semibold">{v}</p></div>)}
      </div>
      <p className="px-5 pb-4 text-xs text-muted">
        {data.verified === 0 ? "No outcomes have been verified yet, so accuracy is not calculated. Record outcomes on a customer's page." : data.note}
      </p>
    </Card>
  );
}

const GRANULARITY = [["day", "Daily"], ["week", "Weekly"], ["month", "Monthly"]];

function RiskTab({ range }) {
  const [granularity, setGranularity] = useState("day");
  const dist = useApi("/analytics/risk-distribution", range);
  const trends = useApi("/analytics/trends", { ...range, granularity });
  if (dist.loading && !dist.data) return <Spinner />;
  if (dist.error) return <Alert>{dist.error}</Alert>;
  const d = dist.data;
  if (d.classes.default + d.classes.no_default === 0) return <Card><EmptyState icon={BarChart3} title="No predictions in this period" /></Card>;
  return (
    <>
    <PeriodSummary range={range} />
    <OutcomeSummary range={range} />
    <div className="grid gap-6 lg:grid-cols-2">
      <ChartCard title="Default prediction distribution" subtitle="Predicted class, using the threshold active at prediction time">
        <SimpleBars data={[{ name: "No default", value: d.classes.no_default }, { name: "Default", value: d.classes.default }]} x="name" bars={[{ key: "value", name: "Customers" }]} />
      </ChartCard>
      <ChartCard title="Risk category distribution"><RiskBars risk={d.risk} height={240} /></ChartCard>
      <ChartCard title="Probability distribution" subtitle="Customers per 10-point probability band">
        <SimpleBars data={d.probability_histogram} x="bin" bars={[{ key: "count", name: "Customers" }]} />
      </ChartCard>
      <Card>
        <CardHeader
          title="Prediction activity over time"
          subtitle="Predictions and predicted defaults per local calendar period (weeks start Monday)"
          action={
            <div className="flex rounded-[10px] border border-line p-0.5 text-xs" role="group" aria-label="Trend granularity">
              {GRANULARITY.map(([g, l]) => (
                <button key={g} onClick={() => setGranularity(g)} aria-pressed={granularity === g}
                  className={`rounded-lg px-2.5 py-1 ${granularity === g ? "bg-primary-soft font-medium text-primary" : "text-muted"}`}>{l}</button>
              ))}
            </div>
          }
        />
        <div className="p-4">
          <TrendLine data={trends.data || []} lines={[{ key: "total", name: "Predictions" }, { key: "defaults", name: "Predicted default", color: RISK_COLORS.High }]} />
        </div>
      </Card>
    </div>
    </>
  );
}

const STAT_FMT = (field, v) => {
  if (v == null) return "—";
  if (/RATIO/.test(field)) return pct(v);
  if (/AMT|LIMIT_BAL/.test(field)) return num(v, 0);
  return num(v, 1);
};

function InputStatistics({ range }) {
  const { data, error } = useApi("/analytics/input-statistics", range);
  if (error) return <Alert>{error}</Alert>;
  if (!data) return null;
  return (
    <Card className="lg:col-span-2">
      <CardHeader title="Customer input statistics" subtitle="Calculated from stored application predictions in the selected range (amounts in NT$)" />
      <Table rowKey="field" rows={data.fields} columns={[
        { key: "field", header: "Input", render: (r) => <span className="font-medium">{label(r.field)}{r.source === "engineered" && <span className="ml-1.5 text-xs text-muted">(engineered)</span>}</span> },
        { key: "count", header: "Records", align: "right" },
        ...["mean", "median", "min", "max"].map((k) => ({ key: k, header: k[0].toUpperCase() + k.slice(1), align: "right", render: (r) => STAT_FMT(r.field, r[k]) })),
      ]} />
    </Card>
  );
}

function BehaviourTab({ range }) {
  const { data, loading, error } = useApi("/analytics/financial-behaviour", range);
  if (loading) return <Spinner />;
  if (error) return <Alert>{error}</Alert>;
  if (!data.count) return <Card><EmptyState icon={BarChart3} title="No predictions in this period" /></Card>;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <InputStatistics range={range} />
      <ChartCard title="Customer age groups"><SimpleBars data={defaultSplit(data.age_groups)} x="group" bars={splitBars} /></ChartCard>
      <ChartCard title="Credit limit distribution" subtitle="NT$"><SimpleBars data={defaultSplit(data.credit_limit)} x="group" bars={splitBars} /></ChartCard>
      <ChartCard title="Repayment delay analysis" subtitle="Longest delay across six months"><SimpleBars data={defaultSplit(data.repayment_delay)} x="group" bars={splitBars} /></ChartCard>
      <ChartCard title="Credit utilisation analysis" subtitle="September bill ÷ credit limit"><SimpleBars data={defaultSplit(data.credit_utilization)} x="group" bars={splitBars} /></ChartCard>
      <ChartCard title="Bill amount analysis" subtitle="Average 6-month bill by predicted class">
        <SimpleBars data={data.avg_bill_by_class} x="group" bars={[{ key: "average", name: "Average bill" }]} yFormatter={(v) => `${num(v / 1000, 0)}K`} />
      </ChartCard>
      <ChartCard title="Previous payment analysis" subtitle="Average total 6-month payment by predicted class">
        <SimpleBars data={data.total_payment_by_class} x="group" bars={[{ key: "average", name: "Average total paid", color: RISK_COLORS.Low }]} yFormatter={(v) => `${num(v / 1000, 0)}K`} />
      </ChartCard>
    </div>
  );
}

function Heatmap({ columns, matrix }) {
  const color = (v) => {
    const a = Math.min(1, Math.abs(v));
    return v >= 0 ? `rgba(36,87,197,${a * 0.85})` : `rgba(217,75,75,${a * 0.85})`;
  };
  return (
    <div className="overflow-x-auto">
      <table className="text-[11px]">
        <thead>
          <tr><th />{columns.map((c) => <th key={c} className="h-24 w-14 align-bottom font-medium text-muted"><span className="inline-block -rotate-45 whitespace-nowrap">{c}</span></th>)}</tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={columns[i]}>
              <th className="pr-2 text-right font-medium text-muted">{columns[i]}</th>
              {row.map((v, j) => (
                <td key={j} title={`${columns[i]} × ${columns[j]}: ${v}`} className="num h-10 w-14 text-center" style={{ background: color(v), color: Math.abs(v) > 0.5 ? "#fff" : "var(--color-ink)" }}>
                  {v.toFixed(2)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function HistoricalTab() {
  const { data, loading, error } = useApi("/analytics/historical");
  if (loading) return <Spinner />;
  if (error) return <Alert>{error}</Alert>;
  const rate = (rows) => rows.map((r) => ({ ...r, rate: +(r.default_rate * 100).toFixed(1) }));
  return (
    <>
      <Alert tone="info">
        <b>Historical training data.</b> {data.source} These charts describe actual outcomes in the original dataset and are kept separate from your live predictions.
      </Alert>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {data.evaluation_metrics && (
          <Card className="lg:col-span-2">
            <CardHeader title="Historical evaluation metrics" subtitle={data.evaluation_metrics.source} />
            <div className="grid grid-cols-2 gap-4 p-5 sm:grid-cols-4 xl:grid-cols-8">
              {[["Accuracy", "accuracy"], ["Precision", "precision"], ["Recall", "recall"], ["F1-score", "f1_score"], ["ROC-AUC", "roc_auc"], ["PR-AUC", "pr_auc"], ["Balanced acc.", "balanced_accuracy"], ["Specificity", "specificity"]].map(([l, k]) => (
                <div key={k}><p className="text-xs text-muted">{l}</p><p className="num mt-0.5 text-lg font-semibold">{["accuracy", "precision", "recall", "balanced_accuracy", "specificity"].includes(k) ? pct(data.evaluation_metrics.metrics[k]) : data.evaluation_metrics.metrics[k].toFixed(3)}</p></div>
              ))}
            </div>
          </Card>
        )}
        <ChartCard title="Actual historical default distribution" subtitle={`${num(data.rows)} customers · ${pct(data.default_distribution.default / data.rows)} defaulted`}>
          <SimpleBars data={[{ name: "No default", value: data.default_distribution.no_default }, { name: "Default", value: data.default_distribution.default }]} x="name" bars={[{ key: "value", name: "Customers" }]} />
        </ChartCard>
        <ChartCard title="Age distribution" subtitle="Number of customers per age group">
          <SimpleBars data={rate(data.age_groups)} x="group" bars={[{ key: "count", name: "Customers" }]} />
        </ChartCard>
        <ChartCard title="Credit limit distribution" subtitle="Actual default rate (%) by credit limit">
          <SimpleBars data={rate(data.limit_groups)} x="group" bars={[{ key: "rate", name: "Default rate %", color: RISK_COLORS.High }]} />
        </ChartCard>
        <ChartCard title="Repayment status distribution" subtitle="September status (PAY_0): actual default rate (%)">
          <SimpleBars data={rate(data.pay0_status)} x="group" bars={[{ key: "rate", name: "Default rate %", color: RISK_COLORS.High }]} />
        </ChartCard>
        <ChartCard title="Bill and payment analysis" subtitle="Average monthly bill and payment by actual outcome (NT$)" className="lg:col-span-2">
          <TrendLine data={data.bill_payment_by_month} x="month" yFormatter={(v) => `${num(v / 1000, 0)}K`} lines={[
            { key: "avg_bill_default", name: "Bill – defaulted", color: RISK_COLORS.High },
            { key: "avg_bill_no_default", name: "Bill – did not default", color: CHART.primary },
            { key: "avg_pay_default", name: "Payment – defaulted", color: RISK_COLORS.Medium },
            { key: "avg_pay_no_default", name: "Payment – did not default", color: RISK_COLORS.Low },
          ]} />
        </ChartCard>
        <ChartCard title="Correlation heatmap" subtitle="Pearson correlation of selected inputs with the actual default outcome" className="lg:col-span-2">
          <Heatmap {...data.correlation} />
        </ChartCard>
      </div>
    </>
  );
}

export default function Analytics() {
  const [tab, setTab] = useState("risk");
  const [picker, setPicker] = useState(EMPTY_RANGE);
  const range = rangeParams(picker);
  const hasPredictions = useHasPredictions();
  return (
    <>
      <PageHeader title="Analytics" description="Patterns in your stored predictions, plus the historical dataset the model learned from."
        actions={tab !== "historical" && hasPredictions !== false && <DatePresets value={picker} onChange={setPicker} />} />
      <div className="mb-6 flex gap-1 border-b border-line" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={`-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-sm font-medium ${tab === t.id ? "border-primary text-primary" : "border-transparent text-muted hover:text-ink"}`}>
            {t.id === "historical" && <Database className="h-4 w-4" />}{t.label}
          </button>
        ))}
      </div>
      {tab !== "historical" && hasPredictions === false && <NoPredictionsYet />}
      {tab !== "historical" && hasPredictions !== false && (
        <p className="mb-4 text-xs text-muted">
          <span className="mr-1.5 rounded-md bg-primary-soft px-1.5 py-0.5 font-medium text-primary">Application predictions</span>
          Records created in your account. Calendar boundaries use your time zone.
        </p>
      )}
      {tab === "risk" && hasPredictions !== false && <RiskTab range={range} />}
      {tab === "behaviour" && hasPredictions !== false && <BehaviourTab range={range} />}
      {tab === "historical" && <HistoricalTab />}
    </>
  );
}
