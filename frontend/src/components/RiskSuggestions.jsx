// v1.2 Risk Improvement Suggestions: rule-based observations of the stored inputs.
// Deliberately separate from (and labelled differently to) the model's SHAP explanation.
import { CheckCircle2, Clock, Gauge, Lightbulb, TrendingUp, Wallet } from "lucide-react";
import { useApi } from "../hooks/useApi";
import { Alert, Card, CardHeader, Spinner } from "./ui";

const ICONS = { clock: Clock, gauge: Gauge, wallet: Wallet, "trending-up": TrendingUp };
const TONE = { high: "bg-risk-high-soft text-risk-high", medium: "bg-risk-medium-soft text-risk-medium-ink", low: "bg-primary-soft text-primary" };

export default function RiskSuggestions({ predictionId }) {
  const { data, error, loading } = useApi(predictionId ? `/predictions/${predictionId}/suggestions` : null, null, { enabled: !!predictionId });
  return (
    <Card data-testid="risk-suggestions">
      <CardHeader title="Risk Improvement Suggestions" subtitle="Rule-based observations of the entered values — not the model's explanation." />
      <div className="p-5">
        {loading && !data ? <Spinner label="Checking inputs…" /> : error ? <Alert>{error}</Alert> : data && (
          <>
            {data.suggestions.length === 0 ? (
              <div className="flex items-start gap-3 rounded-[10px] bg-risk-low-soft px-3.5 py-3 text-[13px] text-risk-low-ink">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> {data.positive_message}
              </div>
            ) : (
              <ul className="space-y-3">
                {data.suggestions.map((s) => {
                  const Icon = ICONS[s.icon] || Lightbulb;
                  return (
                    <li key={s.code} className="flex gap-3" data-code={s.code}>
                      <span className={`mt-0.5 h-fit rounded-lg p-1.5 ${TONE[s.severity] || TONE.low}`}><Icon className="h-4 w-4" /></span>
                      <div className="text-[13px]">
                        <p className="font-semibold text-ink">{s.title}</p>
                        <p className="text-ink">{s.text}</p>
                        <p className="mt-0.5 text-xs text-muted">{s.evidence}</p>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
            <p className="mt-4 text-xs leading-relaxed text-muted">{data.disclaimer}</p>
          </>
        )}
      </div>
    </Card>
  );
}
