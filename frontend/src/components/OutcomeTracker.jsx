// v1.2 Actual Outcome Tracking for one prediction record. Recorded manually by the record's owner;
// the stored prediction itself is never changed.
import { useEffect, useState } from "react";
import api, { errorMessage } from "../services/api";
import { dateTime, pct } from "../utils/format";
import { Alert, Button, Card, CardHeader, ClassBadge, Field, RiskBadge, Select, Spinner } from "./ui";

export const OUTCOME_OPTIONS = [
  { value: "PENDING", label: "Pending – not yet verified" },
  { value: "DEFAULTED", label: "Actually defaulted" },
  { value: "PAID", label: "Paid successfully" },
];

export default function OutcomeTracker({ predictionId, onChange }) {
  const [data, setData] = useState(null);
  const [value, setValue] = useState("PENDING");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get(`/predictions/${predictionId}/outcome`)
      .then((r) => { setData(r.data); setValue(r.data.actual_outcome); setNote(r.data.note || ""); })
      .catch((e) => setMsg({ tone: "error", text: errorMessage(e) }));
  }, [predictionId]);

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.put(`/predictions/${predictionId}/outcome`, { outcome: value, note: note.trim() || null });
      setData(r.data);
      setMsg({ tone: "success", text: "Actual outcome saved." });
      onChange?.(r.data);
    } catch (e) {
      setMsg({ tone: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card data-testid="outcome-tracker">
      <CardHeader title="Actual outcome" subtitle="Record what actually happened after this prediction. Entered manually; not checked against bank records." />
      {!data ? (msg ? <div className="p-5"><Alert>{msg.text}</Alert></div> : <Spinner />) : (
        <div className="space-y-4 p-5">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-[13px]">
            <div><dt className="text-muted">Customer ID</dt><dd className="font-medium">{data.customer_reference}</dd></div>
            <div><dt className="text-muted">Prediction date</dt><dd className="font-medium">{dateTime(data.prediction_date)}</dd></div>
            <div><dt className="text-muted">Predicted outcome</dt><dd><ClassBadge value={data.predicted_class} /></dd></div>
            <div><dt className="text-muted">Predicted probability</dt><dd className="num font-medium">{pct(data.default_probability)}</dd></div>
            <div><dt className="text-muted">Predicted risk</dt><dd><RiskBadge risk={data.risk_category} /></dd></div>
            <div><dt className="text-muted">Last updated</dt><dd className="font-medium">{data.last_updated ? dateTime(data.last_updated) : "Never recorded"}</dd></div>
            <div className="col-span-2">
              <dt className="text-muted">Actual outcome</dt>
              <dd className="font-medium" data-testid="actual-outcome">
                {data.actual_outcome_label}
                {data.prediction_correct != null && (
                  <span className={`ml-2 rounded-md px-2 py-0.5 text-xs font-semibold ${data.prediction_correct ? "bg-risk-low-soft text-risk-low" : "bg-risk-high-soft text-risk-high"}`}>
                    Prediction {data.prediction_correct ? "correct" : "incorrect"}
                  </span>
                )}
              </dd>
            </div>
          </dl>
          {msg && <Alert tone={msg.tone} onClose={() => setMsg(null)}>{msg.text}</Alert>}
          <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
            <Field label="Update actual outcome" htmlFor="actual_outcome">
              <Select id="actual_outcome" placeholder="Choose an outcome…" options={OUTCOME_OPTIONS} value={value} onChange={(e) => setValue(e.target.value)} />
            </Field>
            <Button onClick={save} loading={busy} disabled={!value || (value === data.actual_outcome && (note.trim() || null) === (data.note || null))}>Save outcome</Button>
          </div>
          <Field label="Note (optional)" htmlFor="outcome_note" hint="Up to 200 characters, e.g. how the outcome was confirmed.">
            <input id="outcome_note" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)}
              className="h-10 w-full rounded-[10px] border border-line bg-card px-3 text-sm focus:border-primary focus:outline-none" />
          </Field>
        </div>
      )}
    </Card>
  );
}
