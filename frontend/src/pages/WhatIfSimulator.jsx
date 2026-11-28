// v1.2 What-if Risk Simulator. Loads a STORED prediction, lets the user edit financial inputs and
// sends them to /api/predict/simulate, which runs the existing model and stores NOTHING.
import { FlaskConical, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { SimpleBars } from "../components/charts";
import { Picker } from "../components/CustomerComparison";
import { Alert, Button, Card, CardHeader, ClassBadge, EmptyState, Field, Input, PageHeader, ProbabilityBar, RiskBadge, Select, Spinner } from "../components/ui";
import api, { errorMessage } from "../services/api";
import { BILL_KEYS, FIELD_HELP, MONTHS, PAY_AMT_KEYS, PAY_STATUS_KEYS, PAY_STATUS_OPTIONS, displayValue, label } from "../utils/fields";
import { CHART, dateTime, pct } from "../utils/format";

const EDITABLE = ["LIMIT_BAL", ...PAY_STATUS_KEYS, ...BILL_KEYS, ...PAY_AMT_KEYS];

function ResultCard({ title, tag, p, testid }) {
  return (
    <Card className="p-5" data-testid={testid}>
      <div className="flex items-start justify-between gap-2">
        <p className="text-[13px] font-medium text-muted">{title}</p>
        <span className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${tag === "Simulated" ? "bg-primary-soft text-primary" : "bg-canvas text-muted"}`}>{tag}</span>
      </div>
      <p className="num mt-2 text-3xl font-semibold">{pct(p.default_probability)}</p>
      <div className="mt-3"><ProbabilityBar value={p.default_probability} threshold={p.threshold_used} /></div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
        <RiskBadge risk={p.risk_category} /><ClassBadge value={p.predicted_class} />
        <span className="text-xs text-muted">threshold {p.threshold_used.toFixed(2)}</span>
      </div>
    </Card>
  );
}

export default function WhatIfSimulator() {
  const [params, setParams] = useSearchParams();
  const [record, setRecord] = useState(null);
  const [form, setForm] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const id = params.get("id");

  useEffect(() => {
    setResult(null);
    setError("");
    if (!id) { setRecord(null); setForm(null); return; }
    api.get(`/predictions/${id}`)
      .then((r) => { setRecord(r.data); setForm({ ...r.data.original_input_data }); })
      .catch((e) => { setRecord(null); setError(errorMessage(e)); });
  }, [id]);

  const changed = useMemo(() => (record && form ? EDITABLE.filter((k) => String(form[k]) !== String(record.original_input_data[k])) : []), [record, form]);
  const invalid = form ? EDITABLE.filter((k) => !/^-?\d+$/.test(String(form[k]).trim())) : [];

  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setResult(null); };
  const simulate = async () => {
    setBusy(true);
    setError("");
    try {
      const inputs = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, parseInt(v, 10)]));
      const { data } = await api.post("/predict/simulate", { prediction_id: record.id, inputs });
      setResult(data);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const fieldInput = (k) => (
    <Field key={k} label={label(k)} htmlFor={`sim_${k}`} hint={FIELD_HELP[k].split(/(?<=[.?])\s/)[0]}>
      {PAY_STATUS_KEYS.includes(k) ? (
        <Select id={`sim_${k}`} options={PAY_STATUS_OPTIONS} value={form[k]} onChange={set(k)} className={changed.includes(k) ? "border-primary!" : ""} />
      ) : (
        <Input id={`sim_${k}`} type="number" step="1" value={form[k]} onChange={set(k)} className={changed.includes(k) ? "border-primary!" : ""} />
      )}
    </Field>
  );

  return (
    <>
      <PageHeader title="What-if Risk Simulator"
        description="Change a stored customer's financial inputs to see how the existing model's estimate responds. Simulations are never saved and never change the customer's record." />
      <Card className="mb-6 p-5">
        <div className="max-w-xl">
          <Picker slot={0} label="Customer to simulate" value={record ? { id: record.id, customer_reference: record.customer_reference, created_at: record.created_at } : null}
            onPick={(v) => setParams(v ? { id: v.id } : {})} />
        </div>
      </Card>
      {error && <div className="mb-4"><Alert onClose={() => setError("")}>{error}</Alert></div>}
      {!id ? (
        <Card><EmptyState icon={FlaskConical} title="Select a customer to start" description="Search your stored predictions above, or use “Simulate changes” on a customer's page." /></Card>
      ) : !record ? (error ? null : <Spinner />) : (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
          <div className="space-y-5">
            <Card>
              <CardHeader title="Financial inputs" subtitle={`${changed.length} field${changed.length === 1 ? "" : "s"} changed from the stored values. Demographics stay as stored.`}
                action={<Button size="sm" variant="ghost" icon={RotateCcw} disabled={!changed.length} onClick={() => { setForm({ ...record.original_input_data }); setResult(null); }}>Reset</Button>} />
              <div className="space-y-5 p-5">
                <p className="text-xs text-muted">
                  Fixed: age {record.original_input_data.AGE}, {displayValue("SEX", record.original_input_data.SEX).toLowerCase()},{" "}
                  {displayValue("EDUCATION", record.original_input_data.EDUCATION).toLowerCase()}, {displayValue("MARRIAGE", record.original_input_data.MARRIAGE).toLowerCase()}.
                </p>
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{fieldInput("LIMIT_BAL")}</div>
                <p className="text-sm font-semibold">Repayment status (Sep → Apr)</p>
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{PAY_STATUS_KEYS.map(fieldInput)}</div>
                <p className="text-sm font-semibold">Bill amounts (NT$)</p>
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{BILL_KEYS.map(fieldInput)}</div>
                <p className="text-sm font-semibold">Payments (NT$)</p>
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{PAY_AMT_KEYS.map(fieldInput)}</div>
                {invalid.length > 0 && <Alert>Enter whole numbers for: {invalid.map(label).join(", ")}.</Alert>}
                <Button icon={FlaskConical} loading={busy} disabled={invalid.length > 0} onClick={simulate}>Simulate</Button>
              </div>
            </Card>
          </div>
          <div className="space-y-5 xl:sticky xl:top-4 xl:self-start">
            <ResultCard title={`Original · ${dateTime(record.created_at)}`} tag="Stored" p={record} testid="original-card" />
            {result ? (
              <>
                <ResultCard title="Simulated prediction (not saved)" tag="Simulated" p={result.simulation} testid="simulated-card" />
                <Card>
                  <CardHeader title="Comparison" />
                  <div className="p-4">
                    <table className="mb-4 w-full text-[13px]" data-testid="sim-comparison">
                      <thead><tr className="text-left text-xs uppercase text-muted"><th className="py-1.5">Metric</th><th>Original</th><th>Simulated</th></tr></thead>
                      <tbody>
                        <tr className="border-t border-line"><td className="py-2 text-muted">Default probability</td><td className="num font-medium">{pct(result.original.default_probability)}</td><td className="num font-medium">{pct(result.simulation.default_probability)}</td></tr>
                        <tr className="border-t border-line"><td className="py-2 text-muted">Risk category</td><td><RiskBadge risk={result.original.risk_category} /></td><td><RiskBadge risk={result.simulation.risk_category} /></td></tr>
                        <tr className="border-t border-line"><td className="py-2 text-muted">Predicted outcome</td><td><ClassBadge value={result.original.predicted_class} /></td><td><ClassBadge value={result.simulation.predicted_class} /></td></tr>
                      </tbody>
                    </table>
                    <SimpleBars height={180} data={[{ name: "Original", value: +(result.original.default_probability * 100).toFixed(1) }, { name: "Simulated", value: +(result.simulation.default_probability * 100).toFixed(1) }]}
                      x="name" bars={[{ key: "value", name: "Probability %", color: CHART.primary }]} yFormatter={(v) => `${v}%`} />
                    <p className="mt-2 text-[13px]">Change: <b className="num">{result.probability_change >= 0 ? "+" : ""}{(result.probability_change * 100).toFixed(1)} points</b></p>
                    {result.changed_fields.length > 0 && (
                      <ul className="mt-2 space-y-0.5 text-xs text-muted">
                        {result.changed_fields.map((c) => <li key={c.field}>{label(c.field)}: {displayValue(c.field, c.original)} → {displayValue(c.field, c.simulated)}</li>)}
                      </ul>
                    )}
                    <p className="mt-3 text-xs text-muted">{result.note} The simulated result uses your current threshold ({result.simulation.threshold_used}) and risk bands.</p>
                  </div>
                </Card>
              </>
            ) : (
              <Card className="p-5 text-[13px] text-muted">Edit any input and select <b className="text-ink">Simulate</b>. The result is labelled as simulated and is not stored. <Link className="font-medium text-primary" to={`/customers/${record.id}`}>Back to customer</Link></Card>
            )}
          </div>
        </div>
      )}
    </>
  );
}
