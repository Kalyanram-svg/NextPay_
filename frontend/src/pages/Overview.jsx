import { AlertTriangle, Gauge, ShieldCheck, Target, Users } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { RiskBars, SimpleBars } from "../components/charts";
import NoPredictionsYet, { useHasPredictions } from "../components/NoPredictionsYet";
import {
  Alert, Button, Card, CardHeader, ClassBadge, DateRange, EmptyState, PageHeader, RiskBadge, Spinner, Stat, Table,
} from "../components/ui";
import { useApi } from "../hooks/useApi";
import { CHART, RISK_COLORS, dateTime, pct } from "../utils/format";

function groupActivity(trends, mode) {
  if (mode === "daily") return trends.map((t) => ({ ...t, label: t.date.slice(5) }));
  const by = {};
  trends.forEach((t) => {
    const m = t.date.slice(0, 7);
    by[m] = by[m] || { label: m, defaults: 0, non_defaults: 0, total: 0 };
    by[m].defaults += t.defaults;
    by[m].non_defaults += t.non_defaults;
    by[m].total += t.total;
  });
  return Object.values(by);
}

export default function Overview() {
  const [range, setRange] = useState({ start: "", end: "" });
  const [mode, setMode] = useState("monthly");
  const navigate = useNavigate();
  const summary = useApi("/analytics/summary", range);
  const trends = useApi("/analytics/trends", range);
  const metrics = useApi("/model/metrics");
  const recent = useApi("/predictions", { page_size: 6, ...range });
  const hasPredictions = useHasPredictions();
  const activity = useMemo(() => groupActivity(trends.data || [], mode), [trends.data, mode]);

  const s = summary.data;
  if (hasPredictions === false) return (
    <>
      <PageHeader title="Overview" description="Your prediction activity. Every figure is calculated from records stored in your account." />
      <NoPredictionsYet />
    </>
  );
  if (summary.loading && !s) return <Spinner />;

  return (
    <>
      <PageHeader
        title="Overview"
        description="Your prediction activity. Every figure is calculated from records stored in your account."
        actions={<DateRange {...range} onChange={setRange} />}
      />
      {summary.error && <div className="mb-4"><Alert>{summary.error}</Alert></div>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Total customers analysed" value={s?.total ?? "—"} icon={Users} sub={s?.last_prediction_at ? `Last: ${dateTime(s.last_prediction_at)}` : "No predictions yet"} />
        <Stat label="Predicted defaulters" value={s?.predicted_default ?? "—"} icon={AlertTriangle} tone="high" sub={s?.total ? `${pct(s.predicted_default / s.total)} of analysed` : " "} />
        <Stat label="Low-risk customers" value={s?.risk?.Low ?? "—"} icon={ShieldCheck} tone="low" sub={s?.total ? `${pct(s.risk.Low / s.total)} of analysed` : " "} />
        <Stat
          label="Model test accuracy"
          value={metrics.data ? pct(metrics.data.metrics.accuracy, 1) : "—"}
          icon={Target}
          tone="ink"
          sub="20% hold-out set, measured before final refit"
        />
      </div>

      {s?.total === 0 ? (
        <Card className="mt-6">
          <EmptyState icon={Gauge} title="No predictions in this period" description="Run your first risk assessment or upload a CSV to populate the dashboard."
            action={<Button onClick={() => navigate("/risk-assessment")}>New risk assessment</Button>} />
        </Card>
      ) : (
        <>
          <div className="mt-6 grid gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader title="Risk distribution" subtitle="Customers per risk band" />
              <div className="p-4"><RiskBars risk={s?.risk} /></div>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader
                title="Prediction activity"
                subtitle="Predicted default vs. no default"
                action={
                  <div className="flex rounded-[10px] border border-line p-0.5 text-xs">
                    {["daily", "monthly"].map((m) => (
                      <button key={m} onClick={() => setMode(m)} className={`rounded-lg px-2.5 py-1 capitalize ${mode === m ? "bg-primary-soft font-medium text-primary" : "text-muted"}`}>{m}</button>
                    ))}
                  </div>
                }
              />
              <div className="p-4">
                <SimpleBars data={activity} x="label" bars={[
                  { key: "non_defaults", name: "No default", color: CHART.soft, stack: "a" },
                  { key: "defaults", name: "Default", color: RISK_COLORS.High, stack: "a" },
                ]} />
              </div>
            </Card>
          </div>
          <Card className="mt-6">
            <CardHeader title="Recent predictions" action={<Link to="/customers" className="text-[13px] font-medium text-primary">View all</Link>} />
            <Table
              rows={recent.data?.items || []}
              onRowClick={(r) => navigate(`/customers/${r.id}`)}
              columns={[
                { key: "customer_reference", header: "Customer reference", render: (r) => <span className="font-medium">{r.customer_reference}</span> },
                { key: "predicted_class", header: "Predicted result", render: (r) => <ClassBadge value={r.predicted_class} /> },
                { key: "default_probability", header: "Default probability", align: "right", render: (r) => pct(r.default_probability) },
                { key: "risk_category", header: "Risk", render: (r) => <RiskBadge risk={r.risk_category} /> },
                { key: "created_at", header: "Prediction date", render: (r) => dateTime(r.created_at) },
                { key: "view", header: "", align: "right", render: (r) => <Link className="font-medium text-primary" to={`/customers/${r.id}`} onClick={(e) => e.stopPropagation()}>View details</Link> },
              ]}
            />
          </Card>
        </>
      )}
    </>
  );
}
