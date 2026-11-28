import { AlertTriangle, CreditCard, Gauge, Users } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { naMoney, naPct, ProfileChip } from "../components/FinancialAnalysis";
import NoPredictionsYet from "../components/NoPredictionsYet";
import { RiskBars, SimpleBars } from "../components/charts";
import { Alert, Card, CardHeader, EmptyState, Field, PageHeader, RiskBadge, Select, Spinner, Stat, Table } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { CHART, RISK_COLORS, pct } from "../utils/format";

const RISK_OPTIONS = ["Low", "Medium", "High"].map((r) => ({ value: r, label: r }));

export default function PortfolioInsights() {
  const navigate = useNavigate();
  const [filters, setFilters] = useState({ risk_category: "", profile: "", band: "", delay_category: "" });
  const { data, error, loading } = useApi("/financial/portfolio", filters);
  const set = (k) => (e) => setFilters({ ...filters, [k]: e.target.value });
  const opts = data?.filter_options;
  const m = data?.metrics;

  const header = <PageHeader title="Portfolio Financial Insights"
    description="Each customer counted once, using their latest stored prediction. Simulations are never included." />;
  if (loading && !data) return <>{header}<Spinner /></>;
  if (error) return <>{header}<Alert>{error}</Alert></>;
  if (data.customers_in_portfolio === 0) return <>{header}<NoPredictionsYet /></>;

  return (
    <>
      {header}
      <Card className="mb-6">
        <div className="grid gap-3 p-5 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Risk category" htmlFor="pf-risk">
            <Select id="pf-risk" value={filters.risk_category} onChange={set("risk_category")} options={RISK_OPTIONS} placeholder="All" />
          </Field>
          <Field label="Behaviour profile" htmlFor="pf-profile">
            <Select id="pf-profile" value={filters.profile} onChange={set("profile")} options={opts.profiles.map((p) => ({ value: p, label: p }))} placeholder="All" />
          </Field>
          <Field label="Utilisation range" htmlFor="pf-band">
            <Select id="pf-band" value={filters.band} onChange={set("band")} options={opts.bands.map((b) => ({ value: b, label: b }))} placeholder="All" />
          </Field>
          <Field label="Payment delays" htmlFor="pf-delay">
            <Select id="pf-delay" value={filters.delay_category} onChange={set("delay_category")}
              options={Object.entries(opts.delay_categories).map(([value, label]) => ({ value, label }))} placeholder="All" />
          </Field>
        </div>
        <p className="px-5 pb-4 text-[12px] text-muted">
          Showing {data.filtered_customers} of {data.customers_in_portfolio} customers.
        </p>
      </Card>

      {data.empty ? (
        <Card><EmptyState title="No customer records match." description="Try clearing one of the filters." /></Card>
      ) : (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Customers" value={m.total_customers} icon={Users} />
            <Stat label="With payment delays" value={m.with_payment_delays} icon={AlertTriangle} tone="high"
              sub={`${m.with_three_plus_delays} with 3 or more delayed months`} />
            <Stat label="High utilisation (>80%)" value={m.high_utilisation} icon={Gauge} tone="high"
              sub={`of ${m.utilisation_eligible} with a valid utilisation`} />
            <Stat label="Average latest utilisation" value={naPct(m.average_utilisation_pct, 0)} icon={CreditCard} tone="ink"
              sub={`Avg bill ${naMoney(m.average_monthly_bill)} · Avg paid ${naMoney(m.average_monthly_payment)}`} />
          </div>

          <Card className="mb-6">
            <CardHeader title="Generated insights" subtitle="Calculated from the filtered customers' stored records" />
            <ul className="list-disc space-y-1.5 px-10 pb-5 pt-4 text-[13px]">
              {data.insights.map((s) => <li key={s}>{s}</li>)}
            </ul>
          </Card>

          <div className="mb-6 grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title="Behaviour profile distribution" subtitle="Repayment profile (one per customer) and extra tags" />
              <div className="px-3 pb-4 pt-4">
                <SimpleBars layout="vertical" height={250} x="name" labelWidth={190}
                  data={[...Object.entries(m.profile_distribution), ...Object.entries(m.tag_counts)].map(([name, value]) => ({ name, value }))}
                  bars={[{ key: "value", name: "Customers", color: CHART.primary }]} />
              </div>
            </Card>
            <Card>
              <CardHeader title="Credit utilisation distribution" subtitle="Latest statement ÷ credit limit" />
              <div className="px-3 pb-4 pt-4">
                <SimpleBars x="name" data={Object.entries(m.utilisation_distribution).map(([name, value]) => ({ name, value }))}
                  bars={[{ key: "value", name: "Customers", color: CHART.soft }]} />
              </div>
            </Card>
            <Card>
              <CardHeader title="Payment delay distribution" subtitle="Number of delayed months out of six" />
              <div className="px-3 pb-4 pt-4">
                <SimpleBars x="delayed_months" data={m.delay_distribution}
                  bars={[{ key: "customers", name: "Customers", color: RISK_COLORS.High }]} />
              </div>
            </Card>
            <Card>
              <CardHeader title="Model risk category" subtitle="From each customer's latest prediction" />
              <div className="px-3 pb-4 pt-4"><RiskBars risk={m.risk_distribution} height={240} /></div>
            </Card>
          </div>

          <Card>
            <CardHeader title="Customers" subtitle="Highest predicted default probability first (up to 200)" />
            <Table rowKey="prediction_id" rows={data.customers} onRowClick={(r) => navigate(`/customers/${r.prediction_id}`)}
              columns={[
                { key: "customer_reference", header: "Customer", render: (r) => <span className="font-medium">{r.customer_reference}</span> },
                { key: "risk_category", header: "Risk", render: (r) => <RiskBadge risk={r.risk_category} /> },
                { key: "default_probability", header: "Probability", align: "right", render: (r) => pct(r.default_probability) },
                { key: "repayment_profile", header: "Behaviour", render: (r) => (
                  <div className="flex flex-wrap gap-1">{[r.repayment_profile, ...r.tags].map((n) => <ProfileChip key={n} name={n} />)}</div>) },
                { key: "delayed_months", header: "Delayed months", align: "right" },
                { key: "utilisation_pct", header: "Utilisation", align: "right", render: (r) => naPct(r.utilisation_pct) },
              ]} />
          </Card>
          <ul className="mt-4 space-y-1 text-[12px] text-muted">{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </>
      )}
    </>
  );
}
