// Consolidated health: every component shows its own real status. Nothing here is hardcoded to "OK".
import { CheckCircle2, CircleHelp, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import api, { errorMessage } from "../services/api";
import { dateTime } from "../utils/format";
import { Card, CardHeader, Spinner } from "./ui";

const GOOD = new Set(["AVAILABLE", "CONNECTED", "LOADED", "VERIFIED", "OPERATIONAL"]);
const TEXT = { AVAILABLE: "Available", UNAVAILABLE: "Unavailable", CONNECTED: "Connected", DISCONNECTED: "Disconnected",
  LOADED: "Loaded", NOT_LOADED: "Not loaded", MISSING: "Missing", VERIFIED: "Verified", FAILED: "Failed",
  OPERATIONAL: "Operational", ERROR: "Error", UNKNOWN: "Unknown" };

function Status({ status, message }) {
  const good = GOOD.has(status);
  const unknown = status === "UNKNOWN";
  const Icon = unknown ? CircleHelp : good ? CheckCircle2 : XCircle;
  return (
    <span className={`inline-flex items-start gap-1.5 ${unknown ? "text-muted" : good ? "text-risk-low" : "text-risk-high"}`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <span><span className="font-medium">{TEXT[status] || status}</span>{message && <span className="block text-xs text-muted">{message}</span>}</span>
    </span>
  );
}

export default function HealthPanel({ title = "Application health" }) {
  const [state, setState] = useState({ loading: true });
  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true }));
    let pub = null, detail = null, pubError = null, detailError = null;
    try { pub = (await api.get("/health")).data; } catch (e) { pubError = e; }
    if (pub) { try { detail = (await api.get("/system/health")).data; } catch (e) { detailError = errorMessage(e); } }
    setState({ loading: false, pub, detail, pubError, detailError, checked: new Date().toISOString() });
  }, []);
  useEffect(() => { load(); }, [load]);

  if (state.loading && !state.checked) return <Card><CardHeader title={title} /><Spinner label="Checking components…" /></Card>;
  const c = state.pub?.components;
  const unknown = { status: "UNKNOWN", message: "Not checked because the API is unreachable." };
  const comp = (k) => (c ? c[k] : unknown);
  const d = state.detail;
  const total = d?.all_predictions ?? d?.your_predictions;
  const rows = [
    ["Backend API", state.pubError ? { status: "UNAVAILABLE", message: errorMessage(state.pubError) } : comp("backend_api")],
    ["PostgreSQL", comp("database")],
    ["ML model", comp("ml_model")],
    ["Model artifact", comp("model_artifact")],
    ["Artifact integrity", comp("artifact_integrity")],
    ["Prediction service", c ? { ...c.prediction_service, message: c.prediction_service.test_probability != null
      ? `${c.prediction_service.message} (${c.prediction_service.latency_ms} ms)` : c.prediction_service.message } : unknown],
  ];
  const facts = [
    ["Active model version", d?.active_model_version || "None loaded"],
    ["Prediction threshold", d?.thresholds?.saved != null ? `Saved ${d.thresholds.saved} · active for you ${d.thresholds.active_for_you}` : "—"],
    ["Last prediction", dateTime(total?.last_prediction_at) + (d?.all_predictions ? " (all users)" : "")],
    ["Total predictions", total ? `${total.total}${d?.all_predictions ? " (all users)" : " (yours)"}` : "—"],
    ["Last model verification", d?.last_model_verification ? `${dateTime(d.last_model_verification)} · ${d.last_verification_status}` : "—"],
    ["Migration revision", d?.migration_revision ? <code key="m" className="text-xs">{d.migration_revision}</code> : "—"],
    ["Model drift", "Not monitored by this application"],
  ];
  return (
    <Card>
      <CardHeader title={title} subtitle={`Checked ${dateTime(state.checked)}. Each component is tested separately.`}
        action={<button onClick={load} className="whitespace-nowrap text-[13px] font-medium text-primary">{state.loading ? "Checking…" : "Re-check"}</button>} />
      <dl className="divide-y divide-line text-[13px]" data-testid="health-panel">
        {rows.map(([k, v]) => (
          <div key={k} className="grid grid-cols-[160px_1fr] gap-3 px-5 py-2.5" data-component={k}><dt className="text-muted">{k}</dt><dd><Status {...v} /></dd></div>
        ))}
        {state.detailError && <p className="px-5 py-2.5 text-xs text-risk-high">Details unavailable: {state.detailError}</p>}
        {facts.map(([k, v]) => (
          <div key={k} className="grid grid-cols-[160px_1fr] gap-3 px-5 py-2.5"><dt className="text-muted">{k}</dt><dd className="font-medium">{v}</dd></div>
        ))}
      </dl>
    </Card>
  );
}
