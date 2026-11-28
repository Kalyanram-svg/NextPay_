// v1.2 Prediction History Timeline: all of this user's stored predictions for the same customer reference.
import { History } from "lucide-react";
import { Link } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import { dateTime, pct } from "../utils/format";
import { TrendLine } from "./charts";
import { Alert, Card, CardHeader, ClassBadge, EmptyState, RiskBadge, Spinner } from "./ui";

const OUTCOME = { PENDING: "Pending", DEFAULTED: "Actually defaulted", PAID: "Paid successfully" };
const DOT = { Low: "bg-risk-low", Medium: "bg-risk-medium", High: "bg-risk-high" };

export default function PredictionHistory({ predictionId, refreshKey }) {
  const { data, error, loading } = useApi(`/predictions/${predictionId}/history`, { r: refreshKey });
  const records = data?.records || [];
  const chart = records.map((r) => ({ label: dateTime(r.created_at).replace(/,? \d{1,2}:\d{2}.*$/, ""), probability: +(r.default_probability * 100).toFixed(1) }));
  return (
    <Card data-testid="prediction-history">
      <CardHeader title="Prediction history" subtitle={data ? `${records.length} prediction${records.length === 1 ? "" : "s"} for ${data.customer_reference}, oldest first` : " "} />
      {loading && !data ? <Spinner /> : error ? <div className="p-5"><Alert>{error}</Alert></div> : records.length <= 1 ? (
        <EmptyState icon={History} title="No earlier predictions for this customer"
          description="Only this prediction is stored for this customer reference. Later assessments with the same reference will appear here." />
      ) : (
        <div className="grid gap-6 p-5 lg:grid-cols-2">
          <ol className="relative space-y-4 border-l border-line pl-5">
            {records.map((r) => (
              <li key={r.id} className="relative" data-current={r.is_current || undefined}>
                <span className={`absolute -left-[26px] top-1 h-3 w-3 rounded-full ring-4 ring-white ${DOT[r.risk_category]}`} />
                <p className="text-[13px] font-semibold">{dateTime(r.created_at)}{r.is_current && <span className="ml-2 rounded-md bg-primary-soft px-1.5 py-0.5 text-[11px] text-primary">This record</span>}</p>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[13px]">
                  <span className="num font-medium">{pct(r.default_probability)}</span>
                  <RiskBadge risk={r.risk_category} />
                  <ClassBadge value={r.predicted_class} />
                  <span className="text-xs text-muted">Actual: {OUTCOME[r.actual_outcome]}</span>
                  {!r.is_current && <Link to={`/customers/${r.id}`} className="text-xs font-medium text-primary">Open</Link>}
                </div>
              </li>
            ))}
          </ol>
          <div>
            <p className="mb-2 text-[13px] font-medium">Default probability over time (%)</p>
            <TrendLine data={chart} x="label" lines={[{ key: "probability", name: "Default probability %" }]} height={220} yFormatter={(v) => `${v}%`} />
          </div>
        </div>
      )}
    </Card>
  );
}
