import { ArrowDownUp, Download, GitCompare, Trash2, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert, Button, Card, ClassBadge, DateRange, EmptyState, Input, Modal, PageHeader, RiskBadge, Select, Spinner, Table,
} from "../components/ui";
import CustomerComparison from "../components/CustomerComparison";
import { useApi } from "../hooks/useApi";
import api, { downloadFile, errorMessage } from "../services/api";
import { dateOnly, pct } from "../utils/format";

const timeOnly = (v) => new Date(v).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });

export default function Customers() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [filters, setFilters] = useState({
    search: params.get("search") || "", predicted_class: "", risk_category: "", min_prob: "", max_prob: "",
    start: "", end: "", sort: "created_at", order: "desc", page: 1, page_size: 20, latest_only: true,
  });
  const [selected, setSelected] = useState([]);
  const [confirm, setConfirm] = useState(null);
  const [comparing, setComparing] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  const list = useApi("/predictions", filters);

  useEffect(() => {
    const s = params.get("search") || "";
    setFilters((f) => (f.search === s ? f : { ...f, search: s, page: 1 }));
  }, [params]);

  const update = (patch) => setFilters((f) => ({ ...f, ...patch, page: patch.page ?? 1 }));
  const toggle = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const items = list.data?.items || [];
  const totalPages = list.data ? Math.max(1, Math.ceil(list.data.total / filters.page_size)) : 1;

  const remove = async () => {
    setBusy(true);
    try {
      await api.delete(`/predictions/${confirm.id}`);
      setSelected((s) => s.filter((x) => x !== confirm.id));
      setNotice({ tone: "success", text: `Record ${confirm.customer_reference} deleted.` });
      list.reload();
    } catch (e) {
      setNotice({ tone: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  };

  const exportCsv = async () => {
    try {
      await downloadFile("/predictions/export", "nextpay_predictions.csv", { ids: selected.join(",") });
    } catch (e) {
      setNotice({ tone: "error", text: errorMessage(e) });
    }
  };

  const sortBy = (col) => update({ sort: col, order: filters.sort === col && filters.order === "desc" ? "asc" : "desc" });
  const SortHead = ({ col, children }) => (
    <button onClick={() => sortBy(col)} className="inline-flex items-center gap-1 uppercase">
      {children} <ArrowDownUp className={`h-3 w-3 ${filters.sort === col ? "text-primary" : ""}`} />
    </button>
  );

  return (
    <>
      <PageHeader
        title="Customers"
        description="All prediction records in your account. Select records to export or compare."
        actions={
          <>
            <Button variant="secondary" icon={GitCompare} onClick={() => setComparing(selected.length === 2 ? [...selected] : [])}>
              Compare customers{selected.length === 2 ? " (2 selected)" : ""}
            </Button>
            <Button variant="secondary" icon={Download} disabled={!selected.length} onClick={exportCsv}>
              Export selected ({selected.length})
            </Button>
          </>
        }
      />
      {notice && <div className="mb-4"><Alert tone={notice.tone} onClose={() => setNotice(null)}>{notice.text}</Alert></div>}
      {comparing && <CustomerComparison key={comparing.join(",")} initial={comparing} onClose={() => setComparing(null)} />}
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
          <div className="flex rounded-[10px] border border-line p-0.5 text-xs" role="group" aria-label="Customer view">
            {[[true, "Latest per customer"], [false, "All records"]].map(([v, l]) => (
              <button key={l} onClick={() => update({ latest_only: v })} aria-pressed={filters.latest_only === v}
                className={`rounded-lg px-2.5 py-1.5 ${filters.latest_only === v ? "bg-primary-soft font-medium text-primary" : "text-muted"}`}>{l}</button>
            ))}
          </div>
          <Input
            aria-label="Search reference" placeholder="Search reference…" className="h-9 w-48" value={filters.search}
            onChange={(e) => { update({ search: e.target.value }); setParams(e.target.value ? { search: e.target.value } : {}, { replace: true }); }}
          />
          <Select aria-label="Predicted class" className="h-9 w-40" placeholder="All classes" value={filters.predicted_class}
            options={[{ value: 1, label: "Default" }, { value: 0, label: "No default" }]} onChange={(e) => update({ predicted_class: e.target.value })} />
          <Select aria-label="Risk category" className="h-9 w-36" placeholder="All risks" value={filters.risk_category}
            options={["Low", "Medium", "High"].map((r) => ({ value: r, label: r }))} onChange={(e) => update({ risk_category: e.target.value })} />
          <div className="flex items-center gap-1.5">
            <Input aria-label="Minimum probability %" type="number" min="0" max="100" placeholder="Min %" className="h-9 w-20"
              value={filters.min_prob === "" ? "" : filters.min_prob * 100} onChange={(e) => update({ min_prob: e.target.value === "" ? "" : Math.min(100, Math.max(0, +e.target.value)) / 100 })} />
            <span className="text-xs text-muted">–</span>
            <Input aria-label="Maximum probability %" type="number" min="0" max="100" placeholder="Max %" className="h-9 w-20"
              value={filters.max_prob === "" ? "" : filters.max_prob * 100} onChange={(e) => update({ max_prob: e.target.value === "" ? "" : Math.min(100, Math.max(0, +e.target.value)) / 100 })} />
          </div>
          <DateRange start={filters.start} end={filters.end} onChange={(r) => update(r)} />
        </div>
        {list.error && <div className="p-4"><Alert>{list.error}</Alert></div>}
        {list.loading && !list.data ? <Spinner /> : (
          <Table
            rows={items}
            onRowClick={(r) => navigate(`/customers/${r.id}`)}
            empty={<EmptyState icon={Users} title="No matching records" description="Adjust the filters or create a new risk assessment." />}
            columns={[
              { key: "sel", header: "", className: "w-10", render: (r) => (
                <input type="checkbox" aria-label={`Select ${r.customer_reference}`} checked={selected.includes(r.id)}
                  onClick={(e) => e.stopPropagation()} onChange={() => toggle(r.id)} className="h-4 w-4 accent-primary" />
              ) },
              { key: "customer_reference", header: "Customer ID", render: (r) => (
                <span><span className="font-medium">{r.customer_reference}</span>
                  {r.reference_record_count > 1 && <span className="block text-xs text-muted">{r.reference_record_count} predictions</span>}</span>
              ) },
              { key: "created_at", header: <SortHead col="created_at">{filters.latest_only ? "Latest prediction" : "Prediction date"}</SortHead>, render: (r) => r.created_at
                ? <span className="whitespace-nowrap"><span className="font-semibold text-ink">{dateOnly(r.created_at)}</span><span className="block text-xs text-muted">{timeOnly(r.created_at)}</span></span>
                : <span className="text-muted">No prediction available</span> },
              { key: "default_probability", header: <SortHead col="probability">Probability</SortHead>, align: "right", render: (r) => <span className="font-semibold">{pct(r.default_probability)}</span> },
              { key: "risk_category", header: "Risk category", render: (r) => <RiskBadge risk={r.risk_category} /> },
              { key: "predicted_class", header: "Predicted outcome", render: (r) => <ClassBadge value={r.predicted_class} /> },
              { key: "source", header: "Source", render: (r) => <span className="text-muted">{r.bulk_upload_id ? `Bulk #${r.bulk_upload_id}` : "Manual"}</span> },
              { key: "actions", header: "", align: "right", render: (r) => (
                <button aria-label={`Delete ${r.customer_reference}`} onClick={(e) => { e.stopPropagation(); setConfirm(r); }} className="rounded-lg p-1.5 text-muted hover:bg-red-50 hover:text-risk-high">
                  <Trash2 className="h-4 w-4" />
                </button>
              ) },
            ]}
          />
        )}
        {list.data && list.data.total > 0 && (
          <div className="flex items-center justify-between border-t border-line px-4 py-3 text-[13px] text-muted">
            <span>{list.data.total} {filters.latest_only ? "customers" : "records"} · page {filters.page} of {totalPages}</span>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" disabled={filters.page <= 1} onClick={() => update({ page: filters.page - 1 })}>Previous</Button>
              <Button size="sm" variant="secondary" disabled={filters.page >= totalPages} onClick={() => update({ page: filters.page + 1 })}>Next</Button>
            </div>
          </div>
        )}
      </Card>
      <Modal open={!!confirm} title="Delete prediction record?" onClose={() => setConfirm(null)}
        footer={<><Button variant="secondary" onClick={() => setConfirm(null)}>Cancel</Button><Button variant="danger" loading={busy} onClick={remove}>Delete</Button></>}>
        This permanently removes <b className="text-ink">{confirm?.customer_reference}</b> from your records. The deletion is recorded in the audit log.
      </Modal>
    </>
  );
}
