import { Info } from "lucide-react";
import { SimpleBars } from "../components/charts";
import { Alert, Card, CardHeader, EmptyState, PageHeader, Spinner, Stat, Table } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { label } from "../utils/fields";
import { dateTime, pct } from "../utils/format";

const EXPLAIN = [
  ["Accuracy", "Share of all customers classified correctly. With 78% non-defaulters, a model that always says 'no default' already scores ~78%, so accuracy alone is misleading here."],
  ["Precision", "Of the customers flagged as defaulters, how many actually defaulted. Low precision means many false alarms."],
  ["Recall", "Of the customers who actually defaulted, how many the model caught. Low recall means missed defaulters."],
  ["F1-score", "Harmonic mean of precision and recall: one number that balances false alarms against missed defaulters."],
  ["ROC-AUC", "Probability that a random defaulter gets a higher score than a random non-defaulter. 0.5 = random guessing, 1.0 = perfect ranking."],
  ["PR-AUC", "Area under the precision-recall curve. More informative than ROC-AUC on imbalanced data; the random baseline equals the default rate (~0.22)."],
  ["Confusion matrix", "A 2×2 table of correct and incorrect predictions: true negatives, false positives, false negatives and true positives."],
  ["Feature importance", "How much each input reduced impurity across the forest's splits. It shows what the model relies on overall, not the direction of the effect or causation."],
];

function Confusion({ cm }) {
  const cell = (v, title, good) => (
    <div className={`rounded-[10px] p-4 text-center ${good ? "bg-risk-low-soft" : "bg-risk-high-soft"}`}>
      <p className="num text-2xl font-semibold">{v.toLocaleString()}</p>
      <p className="mt-0.5 text-xs text-muted">{title}</p>
    </div>
  );
  return (
    <div className="grid grid-cols-[auto_1fr_1fr] items-center gap-2 text-[13px]">
      <span />
      <span className="text-center text-xs font-medium text-muted">Predicted: no default</span>
      <span className="text-center text-xs font-medium text-muted">Predicted: default</span>
      <span className="pr-2 text-right text-xs font-medium text-muted">Actual: no default</span>
      {cell(cm.tn, "True negatives", true)}
      {cell(cm.fp, "False positives", false)}
      <span className="pr-2 text-right text-xs font-medium text-muted">Actual: default</span>
      {cell(cm.fn, "False negatives", false)}
      {cell(cm.tp, "True positives", true)}
    </div>
  );
}

const STATUS_TONE = { VERIFIED: "text-risk-low", MISMATCH: "text-risk-high", MISSING_ARTIFACT: "text-risk-high", NOT_CONFIGURED: "text-risk-high" };
const short = (c) => (c ? `${c.slice(0, 12)}…${c.slice(-6)}` : "—");

export function IntegrityCard() {
  const { data, error, loading, reload } = useApi("/model/integrity");
  return (
    <Card>
      <CardHeader title="Artifact integrity (SHA-256)" subtitle="The model file is hashed and compared with the trusted EXPECTED_MODEL_SHA256 before it is loaded."
        action={<button onClick={reload} className="whitespace-nowrap text-[13px] font-medium text-primary">Re-check</button>} />
      {loading && !data ? <Spinner /> : error ? <div className="p-5"><Alert>{error}</Alert></div> : (
        <dl className="divide-y divide-line text-[13px]" data-testid="integrity">
          {[
            ["Verification status", <span key="s" className={`font-semibold ${STATUS_TONE[data.status]}`}>{data.status}</span>],
            ["Result", data.message],
            ["Artifact available", data.artifact_available ? "Yes" : "No"],
            ["Model loaded", data.model_loaded ? "Yes" : `No (${data.model_error || "unavailable"})`],
            ["Expected checksum", <code key="e" className="text-xs" title={data.expected_checksum || ""}>{short(data.expected_checksum)}</code>],
            ["Actual checksum", <code key="a" className="text-xs" title={data.actual_checksum || ""}>{short(data.actual_checksum)}</code>],
            ["Last verified", dateTime(data.verified_at)],
          ].map(([k, v]) => <div key={k} className="grid grid-cols-[160px_1fr] gap-3 px-5 py-2.5"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}
        </dl>
      )}
    </Card>
  );
}

export function VersionHistory() {
  const { data, error, loading } = useApi("/model/versions");
  return (
    <Card>
      <CardHeader title="Model version history" subtitle="Every registered artifact. Historical predictions keep the version that produced them." />
      {loading && !data ? <Spinner /> : error ? <div className="p-5"><Alert>{error}</Alert></div> : (
        <Table rows={data.versions} empty={<EmptyState title="No model versions registered" />} columns={[
          { key: "model_version", header: "Version", render: (v) => <span className="font-medium">{v.model_version}{v.active && <span className="ml-2 rounded-full bg-risk-low-soft px-2 py-0.5 text-xs font-semibold text-risk-low">Active</span>}</span> },
          { key: "model_name", header: "Model", render: (v) => <span>{v.model_name}<span className="block text-xs text-muted">{v.artifact_filename}</span></span> },
          { key: "artifact_checksum", header: "SHA-256", render: (v) => <code className="text-xs" title={v.artifact_checksum}>{short(v.artifact_checksum)}</code> },
          { key: "sklearn_version", header: "scikit-learn" },
          { key: "threshold", header: "Threshold", align: "right" },
          { key: "registered_at", header: "Registered", render: (v) => dateTime(v.registered_at) },
          { key: "verified", header: "Last verification", render: (v) => v.last_verified_at
            ? <span><span className={`font-medium ${STATUS_TONE[v.last_verification_status] || ""}`}>{v.last_verification_status}</span><span className="block text-xs text-muted">{dateTime(v.last_verified_at)}</span></span> : "—" },
          { key: "predictions_made", header: "Your predictions", align: "right" },
        ]} />
      )}
    </Card>
  );
}

export default function ModelInsights() {
  const metrics = useApi("/model/metrics");
  const info = useApi("/model/info");
  const fi = useApi("/model/feature-importance");
  if (metrics.loading || info.loading) return <Spinner />;
  if (metrics.error || info.error) return (
    <>
      <PageHeader title="Model Insights" />
      <div className="space-y-6">
        <Alert>{metrics.error || info.error}</Alert>
        <IntegrityCard />
        <VersionHistory />
      </div>
    </>
  );
  const m = metrics.data.metrics;
  const meta = info.data.metadata;
  const top = (fi.data?.features || []).slice(0, 12).map((f) => ({ ...f, name: label(f.feature), pctv: +(f.importance * 100).toFixed(2) }));

  return (
    <>
      <PageHeader title="Model Insights" description={`${info.data.model_name} · version ${info.data.model_version} · decision threshold ${info.data.saved_threshold}`} />
      <Card className="mb-4 flex gap-3 p-4" data-testid="about-metrics">
        <span className="h-fit rounded-lg bg-primary-soft p-2 text-primary"><Info className="h-4 w-4" /></span>
        <div>
          <h3 className="text-sm font-semibold">About Model Evaluation Metrics</h3>
          <p className="mt-1 text-[13px] leading-relaxed text-muted">
            The performance metrics displayed on this page represent historical model evaluation results obtained during the model
            evaluation process. These metrics are not live accuracy measurements of current customer predictions. Actual prediction
            outcomes may differ from the model's estimated probabilities.
          </p>
        </div>
      </Card>
      <Alert tone="info">{metrics.data.source}</Alert>
      <div className="mt-6 grid gap-4 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="Accuracy" value={pct(m.accuracy)} />
        <Stat label="Precision" value={pct(m.precision)} />
        <Stat label="Recall" value={pct(m.recall)} />
        <Stat label="F1-score" value={m.f1_score.toFixed(3)} />
        <Stat label="ROC-AUC" value={m.roc_auc.toFixed(3)} />
        <Stat label="PR-AUC" value={m.pr_auc.toFixed(3)} />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Confusion matrix" subtitle={`${metrics.data.test_rows.toLocaleString()} hold-out customers at threshold ${metrics.data.threshold}`} />
          <div className="p-5">
            <Confusion cm={metrics.data.confusion_matrix} />
            <p className="mt-4 text-xs text-muted">{metrics.data.confusion_matrix_source} Balanced accuracy {pct(m.balanced_accuracy)}, specificity {pct(m.specificity)}.</p>
          </div>
        </Card>
        <Card>
          <CardHeader title="Top 12 features" subtitle="Random Forest importance (one-hot columns summed per input)" />
          <div className="p-4">
            {fi.error ? <Alert>{fi.error}</Alert> : <SimpleBars data={[...top]} x="name" layout="vertical" height={360} bars={[{ key: "pctv", name: "Importance %" }]} xFormatter={(v) => `${v}%`} />}
          </div>
        </Card>
        <Card>
          <CardHeader title="Curves, Brier score and calibration" />
          <div className="space-y-2 p-5 text-[13px] text-muted">
            <p className="flex gap-2"><Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />Not shown, on purpose:</p>
            <ul className="list-disc space-y-1.5 pl-10">
              {Object.entries(metrics.data.unavailable).map(([k, v]) => <li key={k}><b className="text-ink">{k.replace("_", " ")}</b>: {v}</li>)}
            </ul>
            <p className="pt-2">These can only be produced by re-running the notebook's evaluation and saving the hold-out probabilities. Any recalibrated model would be a new model version that needs its own evaluation.</p>
          </div>
        </Card>
        <Card>
          <CardHeader title="Pipeline" subtitle="Read from the loaded artifact" />
          <dl className="divide-y divide-line text-[13px]">
            {[
              ["Estimator", `${meta.estimator_class} (${Object.entries(meta.estimator_params).map(([k, v]) => `${k}=${v}`).join(", ")})`],
              ["Pipeline steps", meta.pipeline_steps.join(" → ")],
              ["Resampling", meta.resampling],
              ["Inputs", `${info.data.raw_features.length} raw + ${info.data.engineered_features.length} engineered = ${info.data.feature_names.length}`],
              ["Training rows (final fit)", meta.training_rows?.toLocaleString()],
              ["scikit-learn", `saved ${meta.sklearn_version_saved} · runtime ${meta.sklearn_version_runtime}`],
              ["Artifact checksum", <code key="c" className="text-xs">{info.data.artifact_checksum.slice(0, 16)}…</code>],
              ["Note", meta.training_note],
            ].map(([k, v]) => (
              <div key={k} className="grid grid-cols-[160px_1fr] gap-3 px-5 py-2.5"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
        </Card>
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <IntegrityCard />
        <VersionHistory />
      </div>
      <Card className="mt-6">
        <CardHeader title="Metric guide" subtitle="Plain-language definitions for the viva" />
        <dl className="grid gap-x-8 gap-y-4 p-5 md:grid-cols-2">
          {EXPLAIN.map(([k, v]) => <div key={k}><dt className="text-[13px] font-semibold">{k}</dt><dd className="mt-0.5 text-[13px] leading-relaxed text-muted">{v}</dd></div>)}
        </dl>
      </Card>
    </>
  );
}
