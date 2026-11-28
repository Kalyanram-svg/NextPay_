import { ArrowDown, ArrowUp, Info, LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { Alert, Button, Card, CardHeader, Field, Input, Modal, PageHeader, Spinner } from "../components/ui";
import HealthPanel from "../components/HealthPanel";
import { useAuth } from "../context/AuthContext";
import { useApi } from "../hooks/useApi";
import api, { errorMessage } from "../services/api";
import { dateOnly, dateTime } from "../utils/format";

const Row = ({ k, v }) => (
  <div className="grid grid-cols-[180px_1fr] gap-3 px-5 py-2.5 text-[13px]"><dt className="text-muted">{k}</dt><dd className="font-medium">{v}</dd></div>
);

export default function Settings() {
  const { logout } = useAuth();
  const settings = useApi("/settings");
  const [bands, setBands] = useState({ low: "", med: "" });
  const [bandMsg, setBandMsg] = useState(null);
  const [thr, setThr] = useState("");
  const [thrModal, setThrModal] = useState(null);
  const [thrMsg, setThrMsg] = useState(null);
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm: "" });
  const [pwMsg, setPwMsg] = useState(null);
  const [busy, setBusy] = useState("");

  useEffect(() => {
    if (settings.data) {
      setBands({ low: Math.round(settings.data.risk_bands.low_max * 100), med: Math.round(settings.data.risk_bands.medium_max * 100) });
      setThr(settings.data.threshold.active ?? "");
    }
  }, [settings.data]);

  if (settings.loading) return <Spinner />;
  if (settings.error) return <Alert>{settings.error}</Alert>;
  const s = settings.data;

  const saveBands = async () => {
    const low = +bands.low / 100, med = +bands.med / 100;
    if (!(low > 0 && med < 1 && low < med)) return setBandMsg({ tone: "error", text: "Bands must satisfy 0 < low < medium < 100." });
    setBusy("bands");
    try {
      const { data } = await api.put("/settings/risk-bands", { low_max: low, medium_max: med });
      setBandMsg({ tone: "success", text: `Saved. ${data.note}` });
      settings.reload();
    } catch (e) { setBandMsg({ tone: "error", text: errorMessage(e) }); } finally { setBusy(""); }
  };

  const applyThreshold = async (value) => {
    setBusy("thr");
    try {
      await api.put("/settings/threshold", { threshold: value, acknowledge: true });
      setThrMsg({ tone: "success", text: value == null ? "Restored the model's saved threshold." : `Threshold set to ${value}. New predictions will use it.` });
      settings.reload();
    } catch (e) { setThrMsg({ tone: "error", text: errorMessage(e) }); } finally { setBusy(""); setThrModal(null); }
  };

  const changePw = async (e) => {
    e.preventDefault();
    if (pw.new_password.length < 8) return setPwMsg({ tone: "error", text: "New password must be at least 8 characters." });
    if (pw.new_password !== pw.confirm) return setPwMsg({ tone: "error", text: "Passwords do not match." });
    setBusy("pw");
    try {
      await api.post("/auth/change-password", { current_password: pw.current_password, new_password: pw.new_password });
      setPw({ current_password: "", new_password: "", confirm: "" });
      setPwMsg({ tone: "success", text: "Password changed." });
    } catch (e2) { setPwMsg({ tone: "error", text: errorMessage(e2) }); } finally { setBusy(""); }
  };

  return (
    <>
      <PageHeader title="Settings" description="Application, model, risk configuration and account settings. The trained pipeline itself cannot be modified here." />
      <div className="grid gap-6 lg:grid-cols-2">
        <HealthPanel title="Model & system health" />
        <div className="space-y-6">
          <Card>
            <CardHeader title="Risk bands" subtitle="Display groupings only. They never change the predicted class." />
            <div className="space-y-4 p-5">
              {bandMsg && <Alert tone={bandMsg.tone} onClose={() => setBandMsg(null)}>{bandMsg.text}</Alert>}
              <div className="grid grid-cols-2 gap-4">
                <Field label="Low risk: below (%)" htmlFor="low"><Input id="low" type="number" min="1" max="98" value={bands.low} onChange={(e) => setBands({ ...bands, low: e.target.value })} /></Field>
                <Field label="Medium risk: below (%)" htmlFor="med"><Input id="med" type="number" min="2" max="99" value={bands.med} onChange={(e) => setBands({ ...bands, med: e.target.value })} /></Field>
              </div>
              <p className="text-xs text-muted">Low: 0–{bands.low}% · Medium: {bands.low}–{bands.med}% · High: {bands.med}–100%</p>
              <Button onClick={saveBands} loading={busy === "bands"}>Save risk bands</Button>
            </div>
          </Card>
          <Card>
            <CardHeader title="Decision threshold" subtitle={`Saved in the artifact: ${s.threshold.saved}. Active for you: ${s.threshold.active}.`} />
            <div className="space-y-4 p-5">
              {thrMsg && <Alert tone={thrMsg.tone} onClose={() => setThrMsg(null)}>{thrMsg.text}</Alert>}
              <div className="rounded-[10px] border border-line bg-canvas/60 p-4 text-[13px]" data-testid="threshold-explanation">
                <p className="flex items-center gap-2 font-semibold"><Info className="h-4 w-4 text-primary" />What does the prediction threshold do?</p>
                <p className="mt-1.5 text-muted">
                  The threshold is the probability at which a customer is classified as <b className="text-ink">likely to default</b>.
                  Current value: <b className="num text-ink">{s.threshold.active}</b> (saved in the model: {s.threshold.saved}).
                </p>
                <ul className="mt-2 space-y-1.5">
                  <li className="flex gap-2"><ArrowDown className="mt-0.5 h-4 w-4 shrink-0 text-risk-high" /><span><b>Lower threshold:</b> more customers are classified as likely to default (more warnings, more false alarms).</span></li>
                  <li className="flex gap-2"><ArrowUp className="mt-0.5 h-4 w-4 shrink-0 text-risk-low" /><span><b>Higher threshold:</b> fewer customers are classified as likely to default (stricter, more missed defaulters).</span></li>
                </ul>
                <p className="mt-2 text-muted">
                  It affects the predicted outcome of <b className="text-ink">new</b> predictions, simulations and the reports and analytics built from them.
                  It does not retrain or change the model, and it does not change any predicted probability. The Low / Medium / High risk
                  bands are set separately above.
                </p>
              </div>
              <Alert tone="warning">Changing the threshold changes which customers are classified as defaulters. Hold-out metrics shown in Model Insights were measured at the saved threshold ({s.threshold.saved}) only.</Alert>
              <div className="flex items-end gap-2">
                <Field label="Threshold (0–1)" htmlFor="thr" className="w-40"><Input id="thr" type="number" step="0.01" min="0.01" max="0.99" value={thr} onChange={(e) => setThr(e.target.value)} /></Field>
                <Button variant="secondary" disabled={!(+thr > 0 && +thr < 1) || +thr === s.threshold.active} onClick={() => setThrModal(+thr)}>Apply…</Button>
                {s.threshold.override != null && <Button variant="ghost" loading={busy === "thr"} onClick={() => applyThreshold(null)}>Restore saved</Button>}
              </div>
            </div>
          </Card>
        </div>
        <Card>
          <CardHeader title="Your account" />
          <dl className="divide-y divide-line">
            <Row k="Name" v={s.user.full_name || "—"} />
            <Row k="Email" v={s.user.email} />
            <Row k="Member since" v={dateOnly(s.user.created_at)} />
          </dl>
          <form onSubmit={changePw} className="space-y-3 border-t border-line p-5" noValidate>
            <p className="text-sm font-semibold">Change password</p>
            {pwMsg && <Alert tone={pwMsg.tone} onClose={() => setPwMsg(null)}>{pwMsg.text}</Alert>}
            <Input type="password" aria-label="Current password" placeholder="Current password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            <Input type="password" aria-label="New password" placeholder="New password (min 8)" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
            <Input type="password" aria-label="Confirm new password" placeholder="Confirm new password" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} />
            <div className="flex gap-2">
              <Button type="submit" loading={busy === "pw"}>Update password</Button>
              <Button type="button" variant="danger" icon={LogOut} onClick={logout}>Log out</Button>
            </div>
          </form>
        </Card>
        <Card>
          <CardHeader title="About" />
          <dl className="divide-y divide-line">
            <Row k="Application" v={s.app.name} />
            <Row k="Version" v={s.app.version} />
          </dl>
          <p className="px-5 pb-5 pt-2 text-[13px] text-muted">{s.app.about}</p>
        </Card>
      </div>
      <Modal open={thrModal != null} title="Change the decision threshold?" onClose={() => setThrModal(null)}
        footer={<><Button variant="secondary" onClick={() => setThrModal(null)}>Cancel</Button><Button loading={busy === "thr"} onClick={() => applyThreshold(thrModal)}>I understand, apply {thrModal}</Button></>}>
        New predictions will be classified as <b className="text-ink">default</b> when probability ≥ {thrModal}, instead of the saved {s.threshold.saved}. Existing records keep the threshold they were created with. The change is recorded in the audit log.
      </Modal>
    </>
  );
}
