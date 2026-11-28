import { Bookmark, BookmarkX } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { naPct } from "../components/FinancialAnalysis";
import { Alert, Button, Card, EmptyState, PageHeader, RiskBadge, Spinner, Table } from "../components/ui";
import { useApi } from "../hooks/useApi";
import api, { errorMessage } from "../services/api";
import { dateTime, pct } from "../utils/format";

export default function Watchlist() {
  const navigate = useNavigate();
  const { data, error, loading, setData } = useApi("/watchlist");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");

  const remove = async (ref) => {
    setBusy(ref);
    setMsg("");
    try {
      await api.delete(`/watchlist/${encodeURIComponent(ref)}`);
      setData((d) => ({ ...d, items: d.items.filter((i) => i.customer_reference !== ref) }));
    } catch (e) {
      setMsg(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  const columns = [
    { key: "customer_reference", header: "Customer", render: (r) => <span className="font-medium">{r.customer_reference}</span> },
    { key: "risk_category", header: "Latest risk", render: (r) => (r.risk_category ? <RiskBadge risk={r.risk_category} /> : "N/A") },
    { key: "default_probability", header: "Default probability", align: "right", render: (r) => (r.default_probability == null ? "N/A" : pct(r.default_probability)) },
    { key: "utilisation_pct", header: "Latest utilisation", align: "right", render: (r) => naPct(r.utilisation_pct) },
    { key: "latest_prediction_at", header: "Latest prediction", render: (r) => (r.latest_prediction_at ? dateTime(r.latest_prediction_at) : "N/A") },
    { key: "watchlisted_at", header: "Added", render: (r) => dateTime(r.watchlisted_at) },
    {
      key: "actions", header: "", align: "right",
      render: (r) => (
        <Button size="sm" variant="secondary" icon={BookmarkX} loading={busy === r.customer_reference}
          aria-label={`Remove ${r.customer_reference} from watchlist`}
          onClick={(e) => { e.stopPropagation(); remove(r.customer_reference); }}>Remove</Button>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Watchlist" description="Customers you have bookmarked. Only you can see your watchlist." />
      {msg && <div className="mb-4"><Alert onClose={() => setMsg("")}>{msg}</Alert></div>}
      {loading ? <Spinner /> : error ? <Alert>{error}</Alert> : (
        <Card>
          <Table columns={columns} rows={data.items} rowKey="customer_reference"
            onRowClick={(r) => r.latest_prediction_id && navigate(`/customers/${r.latest_prediction_id}`)}
            empty={<EmptyState icon={Bookmark} title="Your watchlist is empty."
              description="Bookmark customers to access their profiles quickly whenever you need them."
              action={<Button variant="secondary" onClick={() => navigate("/customers")}>Browse customers</Button>} />} />
        </Card>
      )}
    </>
  );
}
