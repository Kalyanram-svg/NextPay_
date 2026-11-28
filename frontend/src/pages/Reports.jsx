import { FileDown, FileText } from "lucide-react";
import { useState } from "react";
import { Alert, Button, Card, CardHeader, EmptyState, Input, PageHeader, RiskBadge, Spinner, Table } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { downloadFile, errorMessage } from "../services/api";
import { dateTime, pct } from "../utils/format";

export default function Reports() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const preds = useApi("/predictions", { search, page, page_size: 10 });
  const uploads = useApi("/bulk-uploads");

  const download = async (key, path, name) => {
    setBusy(key);
    setError("");
    try {
      await downloadFile(path, name);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  const pages = preds.data ? Math.max(1, Math.ceil(preds.data.total / 10)) : 1;

  return (
    <>
      <PageHeader title="Reports" description="Generate PDF reports for individual customers and bulk uploads. “Risk summary” is the one-page-style Customer Risk Summary (suggestions, history and actual outcome); “PDF” is the full detailed report. Only your own records are available." />
      {error && <div className="mb-4"><Alert onClose={() => setError("")}>{error}</Alert></div>}
      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Individual customer reports" action={<Input aria-label="Search reports" placeholder="Search reference…" className="h-9 w-44" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />} />
          {preds.loading && !preds.data ? <Spinner /> : (
            <Table rows={preds.data?.items || []} empty={<EmptyState icon={FileText} title="No customer records" />} columns={[
              { key: "customer_reference", header: "Reference", render: (r) => <span className="font-medium">{r.customer_reference}</span> },
              { key: "p", header: "Probability", align: "right", render: (r) => pct(r.default_probability) },
              { key: "r", header: "Risk", render: (r) => <RiskBadge risk={r.risk_category} /> },
              { key: "d", header: "", align: "right", render: (r) => (
                <span className="inline-flex gap-1.5">
                  <Button size="sm" variant="secondary" icon={FileDown} loading={busy === `s${r.id}`} aria-label={`Download Customer Risk Summary for ${r.customer_reference}`}
                    onClick={() => download(`s${r.id}`, `/reports/customer/${r.id}/summary`, `nextpay_risk_summary_${r.customer_reference}.pdf`)}>Risk summary</Button>
                  <Button size="sm" variant="secondary" icon={FileDown} loading={busy === `c${r.id}`}
                    onClick={() => download(`c${r.id}`, `/reports/customer/${r.id}`, `nextpay_${r.customer_reference}.pdf`)}>PDF</Button>
                </span>
              ) },
            ]} />
          )}
          {pages > 1 && (
            <div className="flex justify-end gap-2 border-t border-line px-4 py-3">
              <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          )}
        </Card>
        <Card>
          <CardHeader title="Bulk prediction reports" />
          {uploads.loading ? <Spinner /> : (
            <Table rows={uploads.data || []} empty={<EmptyState icon={FileText} title="No bulk uploads yet" />} columns={[
              { key: "id", header: "Upload", render: (u) => <span className="font-medium">BU-{String(u.id).padStart(5, "0")}</span> },
              { key: "file_name", header: "File", render: (u) => <span className="block max-w-[160px] truncate">{u.file_name}</span> },
              { key: "v", header: "Valid / total", align: "right", render: (u) => `${u.valid_records} / ${u.total_records}` },
              { key: "created_at", header: "Processed", render: (u) => dateTime(u.created_at) },
              { key: "d", header: "", align: "right", render: (u) => (
                <Button size="sm" variant="secondary" icon={FileDown} loading={busy === `b${u.id}`}
                  onClick={() => download(`b${u.id}`, `/reports/bulk/${u.id}`, `nextpay_bulk_${u.id}.pdf`)}>PDF</Button>
              ) },
            ]} />
          )}
        </Card>
      </div>
    </>
  );
}
