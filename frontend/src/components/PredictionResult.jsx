import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { label } from "../utils/fields";
import { dateTime, pct } from "../utils/format";
import { Card, CardHeader, ClassBadge, DISCLAIMER, ProbabilityBar, RiskBadge } from "./ui";

export function ResultSummary({ p }) {
  return (
    <Card>
      <CardHeader title="Prediction result" subtitle={`Reference ${p.customer_reference}`} action={<RiskBadge risk={p.risk_category} />} />
      <div className="space-y-5 p-5">
        <div>
          <p className="text-[13px] text-muted">Probability of default next month</p>
          <p className="num mt-1 text-4xl font-semibold tracking-tight" data-testid="probability">{pct(p.default_probability, 1)}</p>
          <div className="mt-3">
            <ProbabilityBar value={p.default_probability} threshold={p.threshold_used} />
            <div className="mt-1.5 flex justify-between text-[11px] text-muted">
              <span>0%</span>
              <span>Decision threshold {p.threshold_used.toFixed(2)}</span>
              <span>100%</span>
            </div>
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-[13px]">
          <div><dt className="text-muted">Predicted class</dt><dd className="mt-0.5"><ClassBadge value={p.predicted_class} /></dd></div>
          <div><dt className="text-muted">Decision threshold</dt><dd className="num mt-0.5 font-medium">{p.threshold_used.toFixed(2)}</dd></div>
          <div><dt className="text-muted">Model</dt><dd className="mt-0.5 font-medium">{p.model_name} v{p.model_version_label}</dd></div>
          <div><dt className="text-muted">Timestamp</dt><dd className="mt-0.5 font-medium">{dateTime(p.created_at)}</dd></div>
        </dl>
        <p className="rounded-[10px] bg-canvas px-3 py-2.5 text-xs leading-relaxed text-muted">{DISCLAIMER}</p>
      </div>
    </Card>
  );
}

export function Explanation({ explanation }) {
  if (!explanation) return null;
  const items = explanation.contributions;
  const max = Math.max(...items.map((c) => Math.abs(c.value)), 1e-9);
  return (
    <Card>
      <CardHeader
        title="Why this estimate?"
        subtitle="SHAP contributions from the fitted Random Forest: how much each input moved this probability."
      />
      <div className="p-5">
        <ul className="space-y-2.5">
          {items.map((c) => (
            <li key={c.feature} className="grid grid-cols-[minmax(0,1fr)_120px_64px] items-center gap-3 text-[13px] sm:grid-cols-[220px_1fr_70px]">
              <span className="truncate" title={c.feature}>{label(c.feature)}</span>
              <span className="relative h-2 rounded-full bg-canvas">
                <span
                  className={`absolute top-0 h-2 rounded-full ${c.value > 0 ? "left-1/2 bg-risk-high" : "right-1/2 bg-risk-low"}`}
                  style={{ width: `${(Math.abs(c.value) / max) * 50}%` }}
                />
                <span className="absolute left-1/2 top-[-3px] h-3.5 w-px bg-line" />
              </span>
              <span className={`num flex items-center justify-end gap-0.5 font-medium ${c.value > 0 ? "text-risk-high" : "text-risk-low"}`}>
                {c.value > 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}
                {(Math.abs(c.value) * 100).toFixed(1)}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-xs leading-relaxed text-muted">
          Values are percentage points relative to the model's baseline of {pct(explanation.base_value, 1)} (≈50% because training was
          rebalanced with SMOTENC). Red bars raised the estimate, green bars lowered it. These describe what the model reacted to; they
          are not proof of what causes default.
        </p>
      </div>
    </Card>
  );
}
