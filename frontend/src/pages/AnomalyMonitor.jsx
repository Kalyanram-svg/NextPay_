import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnomalyList, useReviewToggle } from "../components/FinancialAnalysis";
import { Alert, Card, CardHeader, Field, PageHeader, Select, Spinner, Stat } from "../components/ui";
import { useApi } from "../hooks/useApi";

const REVIEW_OPTIONS = [{ value: "not_reviewed", label: "Not reviewed" }, { value: "reviewed", label: "Reviewed" }];

export default function AnomalyMonitor() {
  const [filters, setFilters] = useState({ type: "", severity: "", review: "" });
  const { data, error, loading } = useApi("/financial/anomalies", filters);
  const [flags, setFlags] = useState([]);
  useEffect(() => setFlags(data?.flags || []), [data]);
  const { toggle, busyKey, error: reviewError, clearError } = useReviewToggle(setFlags);
  const set = (k) => (e) => setFilters({ ...filters, [k]: e.target.value });

  const types = data ? Object.entries(data.types).map(([value, label]) => ({ value, label })) : [];
  const severities = data ? data.severities.map((s) => ({ value: s, label: s })) : [];

  return (
    <>
      <PageHeader title="Anomaly Monitor"
        description="Unusual month-on-month changes in each customer's latest stored record. These are prompts for review, not fraud findings." />
      {error && <Alert>{error}</Alert>}
      {data && (
        <div className="mb-6 grid gap-4 sm:grid-cols-3">
          <Stat label="Customers checked" value={data.customers_checked} sub="Latest record per customer" />
          <Stat label="Customers with flags" value={data.flagged_customers} tone="high" sub="Matching the current filters" />
          <Stat label="Flags shown" value={flags.length} tone="ink" />
        </div>
      )}
      <Card>
        <CardHeader title="Flagged changes" subtitle="Most significant first" />
        <div className="grid gap-3 border-b border-line px-5 py-4 sm:grid-cols-3">
          <Field label="Anomaly type" htmlFor="an-type">
            <Select id="an-type" value={filters.type} onChange={set("type")} options={types} placeholder="All types" />
          </Field>
          <Field label="Severity" htmlFor="an-sev">
            <Select id="an-sev" value={filters.severity} onChange={set("severity")} options={severities} placeholder="All severities" />
          </Field>
          <Field label="Review status" htmlFor="an-review">
            <Select id="an-review" value={filters.review} onChange={set("review")} options={REVIEW_OPTIONS} placeholder="All" />
          </Field>
        </div>
        {reviewError && <div className="px-5 pb-3"><Alert onClose={clearError}>{reviewError}</Alert></div>}
        {loading ? <Spinner /> : <AnomalyList flags={flags} onToggle={toggle} busyKey={busyKey} showCustomer />}
        {data && flags.length > 0 && (
          <p className="border-t border-line px-5 py-3 text-[12px] text-muted">
            {data.note} Open a customer from <Link className="text-primary" to="/customers">Customers</Link> to see their full Behaviour Profile tab.
          </p>
        )}
      </Card>
    </>
  );
}
