import { ArrowLeft, FileDown, FlaskConical, Scale, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import CustomerDisputesSection from "../components/CustomerDisputesSection";
import { BehaviourProfile, CreditUtilisation, FinancialHealth, PaymentTrends, WatchlistButton } from "../components/FinancialAnalysis";
import OutcomeTracker from "../components/OutcomeTracker";
import PredictionHistory from "../components/PredictionHistory";
import { Explanation, ResultSummary } from "../components/PredictionResult";
import RiskSuggestions from "../components/RiskSuggestions";
import { Alert, Button, Card, CardHeader, Modal, PageHeader, Spinner } from "../components/ui";
import { useApi } from "../hooks/useApi";
import api, { downloadFile, errorMessage } from "../services/api";
import { BILL_KEYS, PAY_AMT_KEYS, PAY_STATUS_KEYS, displayValue, label } from "../utils/fields";

export const TABS = [
  { id: "prediction", label: "Prediction" },
  { id: "disputes", label: "Customer Data Disputes" },
  { id: "health", label: "Financial Health" },
  { id: "trends", label: "Payment Trends" },
  { id: "utilisation", label: "Credit Utilization" },
  { id: "profile", label: "Behaviour Profile" },
];

function Tabs({ value, onChange }) {
  const onKey = (e) => {
    const i = TABS.findIndex((t) => t.id === value);
    if (e.key === "ArrowRight") onChange(TABS[(i + 1) % TABS.length].id);
    if (e.key === "ArrowLeft") onChange(TABS[(i - 1 + TABS.length) % TABS.length].id);
  };
  return (
    <div role="tablist" aria-label="Customer views" onKeyDown={onKey} className="mb-5 flex gap-1 overflow-x-auto border-b border-line">
      {TABS.map((t) => (
        <button key={t.id} role="tab" id={`tab-${t.id}`} aria-selected={value === t.id} aria-controls={`panel-${t.id}`}
          tabIndex={value === t.id ? 0 : -1} onClick={() => onChange(t.id)}
          className={`-mb-px whitespace-nowrap border-b-2 px-3.5 py-2.5 text-sm font-medium transition-colors ${
            value === t.id ? "border-primary text-primary" : "border-transparent text-muted hover:text-ink"}`}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

function AnalysisPanel({ tab, analysis, predictionId }) {
  if (analysis.loading) return <Spinner label="Analysing financial records…" />;
  if (analysis.error) return <Alert>{analysis.error}</Alert>;
  const a = analysis.data;
  if (tab === "health") return <FinancialHealth a={a} />;
  if (tab === "trends") return <PaymentTrends a={a} />;
  if (tab === "utilisation") return <CreditUtilisation a={a} />;
  return <BehaviourProfile a={a} predictionId={predictionId} />;
}

function KV({ title, data, keys }) {
  return (
    <Card>
      <CardHeader title={title} />
      <dl className="divide-y divide-line">
        {keys.map((k) => (
          <div key={k} className="flex justify-between gap-4 px-5 py-2.5 text-[13px]">
            <dt className="text-muted">{label(k)}</dt>
            <dd className="num text-right font-medium">{displayValue(k, data[k])}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

export default function CustomerDetails() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: p, error, loading, setData } = useApi(`/predictions/${id}`);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [historyKey, setHistoryKey] = useState(0);
  // The active tab is kept in the URL hash (e.g. #trends) so it can be linked and survives a reload.
  const hashTab = location.hash.slice(1);
  const tab = TABS.some((t) => t.id === hashTab) ? hashTab : "prediction";
  const analysis = useApi(`/predictions/${id}/financial-analysis`);
  const changeTab = (t) => navigate({ hash: t === "prediction" ? "" : t }, { replace: true });

  const act = async (name, fn) => {
    setBusy(name);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  if (loading) return <Spinner />;
  if (error) return <Alert>{error} <Link to="/customers" className="font-medium underline">Back to customers</Link></Alert>;

  return (
    <>
      <Link to="/customers" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="h-4 w-4" /> Customers</Link>
      <PageHeader
        title={p.customer_reference}
        description={p.bulk_upload_id ? `Created from bulk upload #${p.bulk_upload_id}` : "Created from Risk Assessment"}
        actions={
          <>
            {analysis.data && <WatchlistButton key={p.customer_reference} reference={p.customer_reference} initial={analysis.data.watchlisted} />}
            <Button variant="secondary" icon={FlaskConical} onClick={() => navigate(`/what-if?id=${p.id}`)}>Simulate changes</Button>
            <Button variant="secondary" icon={FileDown} loading={busy === "summary"}
              onClick={() => act("summary", () => downloadFile(`/reports/customer/${p.id}/summary`, `nextpay_risk_summary_${p.customer_reference}.pdf`))}>
              Download Customer Risk Summary
            </Button>
            <Button variant="secondary" icon={FileDown} loading={busy === "pdf"}
              onClick={() => act("pdf", () => downloadFile(`/reports/customer/${p.id}`, `nextpay_${p.customer_reference}.pdf`))}>
              Download PDF
            </Button>
            <Button variant="danger" icon={Trash2} onClick={() => setConfirm(true)}>Delete</Button>
          </>
        }
      />
      {msg && <div className="mb-4"><Alert onClose={() => setMsg(null)}>{msg}</Alert></div>}
      <Tabs value={tab} onChange={changeTab} />
      {tab !== "prediction" && tab !== "disputes" && (
        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
          <AnalysisPanel tab={tab} analysis={analysis} predictionId={p.id} />
        </div>
      )}
      {tab === "disputes" && (
        <div role="tabpanel" id="panel-disputes" aria-labelledby="tab-disputes">
          <CustomerDisputesSection
            customerReference={p.customer_reference}
            predictionId={p.id}
            originalData={p.original_input_data}
          />
        </div>
      )}
      <div role="tabpanel" id="panel-prediction" aria-labelledby="tab-prediction" hidden={tab !== "prediction"}
        className="grid gap-6 xl:grid-cols-[400px_minmax(0,1fr)]">
        <div className="space-y-6">
          <ResultSummary p={p} />
          <OutcomeTracker predictionId={p.id} onChange={() => setHistoryKey((k) => k + 1)} />
          <RiskSuggestions predictionId={p.id} />
          {p.explanation ? <Explanation explanation={p.explanation} /> : (
            <Card className="p-5 text-[13px] text-muted">
              Explanations for bulk records are computed on request.
              <Button className="mt-3" size="sm" variant="secondary" icon={Sparkles} loading={busy === "explain"}
                onClick={() => act("explain", async () => setData((await api.post(`/predictions/${p.id}/explain`)).data))}>
                Explain this prediction
              </Button>
            </Card>
          )}
        </div>
        <div className="grid content-start gap-6 lg:grid-cols-2">
          <KV title="Customer information" data={p.original_input_data} keys={["LIMIT_BAL", "SEX", "EDUCATION", "MARRIAGE", "AGE"]} />
          <KV title="Repayment status" data={p.original_input_data} keys={PAY_STATUS_KEYS} />
          <KV title="Bill amounts" data={p.original_input_data} keys={BILL_KEYS} />
          <KV title="Previous payments" data={p.original_input_data} keys={PAY_AMT_KEYS} />
          <div className="lg:col-span-2">
            <CustomerDisputesSection
              customerReference={p.customer_reference}
              predictionId={p.id}
              originalData={p.original_input_data}
            />
          </div>
          <div className="lg:col-span-2">
            <PredictionHistory predictionId={p.id} refreshKey={historyKey} />
          </div>
          <div className="lg:col-span-2">
            <KV title="Engineered features (computed by the original preprocessing code)" data={p.engineered_features} keys={Object.keys(p.engineered_features)} />
          </div>
        </div>
      </div>
      <Modal open={confirm} title="Delete prediction record?" onClose={() => setConfirm(false)}
        footer={<><Button variant="secondary" onClick={() => setConfirm(false)}>Cancel</Button>
          <Button variant="danger" loading={busy === "del"} onClick={() => act("del", async () => { await api.delete(`/predictions/${p.id}`); navigate("/customers"); })}>Delete</Button></>}>
        This permanently removes <b className="text-ink">{p.customer_reference}</b>.
      </Modal>
    </>
  );
}
