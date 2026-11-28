// Audit log table with filters, pagination and an event-details dialog.
// Used for the user's own logs (/audit-logs) and the Admin system-wide view (/admin/audit-logs).
import { ClipboardList } from "lucide-react";
import { useState } from "react";
import { useApi } from "../hooks/useApi";
import { dateTime } from "../utils/format";
import { Alert, Button, Card, DateRange, EmptyState, Input, Modal, Select, Spinner, Table } from "./ui";

export const ACTIVITY_TYPES = [
  "USER_REGISTERED", "LOGIN", "LOGIN_FAILED", "LOGOUT", "PASSWORD_CHANGED", "PREDICTION_CREATED", "CUSTOMER_COMPARED",
  "BULK_UPLOAD_STARTED", "BULK_UPLOAD", "REPORT_GENERATED", "REPORT_DOWNLOADED", "RECORD_DELETED", "EXPORT_CSV",
  "SETTINGS_UPDATED", "THRESHOLD_CHANGED", "MODEL_VERSION_REGISTERED", "MODEL_INTEGRITY_VERIFIED", "MODEL_CHECKSUM_FAILED",
  "ADMIN_PROVISIONED", "ADMIN_USER_ACTIVATED", "ADMIN_USER_DEACTIVATED", "ADMIN_ACCESS_DENIED",
];
const LABELS = { BULK_UPLOAD: "Bulk upload completed", BULK_UPLOAD_STARTED: "Bulk upload started", EXPORT_CSV: "Export CSV" };
export const pretty = (t) => LABELS[t] || t.toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export default function AuditTable({ endpoint = "/audit-logs", admin = false, users = [] }) {
  const [f, setF] = useState({ search: "", activity_type: "", status: "", start: "", end: "", user_id: "", system_only: "", page: 1, page_size: 25 });
  const [detail, setDetail] = useState(null);
  const { data, loading, error } = useApi(endpoint, f);
  const update = (patch) => setF((x) => ({ ...x, ...patch, page: patch.page ?? 1 }));
  const pages = data ? Math.max(1, Math.ceil(data.total / f.page_size)) : 1;
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
        <Input aria-label="Search logs" placeholder={admin ? "Search reference, type or email…" : "Search reference or type…"} className="h-9 w-56" value={f.search} onChange={(e) => update({ search: e.target.value })} />
        <Select aria-label="Activity type" className="h-9 w-52" placeholder="All activities" value={f.activity_type}
          options={ACTIVITY_TYPES.map((t) => ({ value: t, label: pretty(t) }))} onChange={(e) => update({ activity_type: e.target.value })} />
        <Select aria-label="Status" className="h-9 w-36" placeholder="Any status" value={f.status}
          options={[{ value: "SUCCESS", label: "Success" }, { value: "FAILURE", label: "Failure" }]} onChange={(e) => update({ status: e.target.value })} />
        {admin && (
          <Select aria-label="Filter by user" className="h-9 w-56" placeholder="All users and System" value={f.system_only ? "system" : f.user_id}
            options={[{ value: "system", label: "System events only" }, ...users.map((u) => ({ value: u.id, label: u.email }))]}
            onChange={(e) => update(e.target.value === "system" ? { system_only: "true", user_id: "" } : { system_only: "", user_id: e.target.value })} />
        )}
        <DateRange start={f.start} end={f.end} onChange={(r) => update(r)} />
      </div>
      {error && <div className="p-4"><Alert>{error}</Alert></div>}
      {loading && !data ? <Spinner /> : (
        <Table rows={data?.items || []} onRowClick={setDetail} empty={<EmptyState icon={ClipboardList} title="No matching activity" />} columns={[
          { key: "created_at", header: "Timestamp", className: "whitespace-nowrap", render: (r) => dateTime(r.created_at) },
          ...(admin ? [{ key: "actor", header: "Actor", render: (r) => r.actor === "System" ? <span className="rounded-md bg-canvas px-2 py-0.5 text-xs font-medium">System</span> : r.actor }] : []),
          { key: "activity_type", header: "Activity", render: (r) => <span className="font-medium">{pretty(r.activity_type)}</span> },
          { key: "status", header: "Status", render: (r) => <span className={`text-xs font-semibold ${r.status === "FAILURE" ? "text-risk-high" : "text-risk-low"}`}>{r.status === "FAILURE" ? "Failure" : "Success"}</span> },
          { key: "entity", header: "Entity", render: (r) => r.entity_type ? <span className="text-muted">{r.entity_type}{r.reference_id ? ` · ${r.reference_id}` : ""}</span> : (r.reference_id || "—") },
          { key: "metadata", header: "Details", render: (r) => (
            <span className="block max-w-[320px] truncate text-xs text-muted">{Object.entries(r.metadata || {}).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ") || "—"}</span>
          ) },
        ]} />
      )}
      {data && data.total > 0 && (
        <div className="flex items-center justify-between border-t border-line px-4 py-3 text-[13px] text-muted">
          <span>{data.total} entries · page {f.page} of {pages}</span>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={f.page <= 1} onClick={() => update({ page: f.page - 1 })}>Previous</Button>
            <Button size="sm" variant="secondary" disabled={f.page >= pages} onClick={() => update({ page: f.page + 1 })}>Next</Button>
          </div>
        </div>
      )}
      <Modal open={!!detail} title={detail ? pretty(detail.activity_type) : ""} onClose={() => setDetail(null)}
        footer={<Button variant="secondary" onClick={() => setDetail(null)}>Close</Button>}>
        {detail && (
          <dl className="space-y-2 text-[13px]" data-testid="audit-detail">
            {[["Event ID", detail.id], ["Timestamp", dateTime(detail.created_at)], ["Actor", detail.actor], ["Status", detail.status],
              ["Entity type", detail.entity_type || "—"], ["Entity ID", detail.reference_id || "—"]].map(([k, v]) => (
              <div key={k} className="grid grid-cols-[110px_1fr] gap-2"><dt>{k}</dt><dd className="font-medium text-ink">{v}</dd></div>
            ))}
            <div><dt className="mb-1">Metadata</dt><dd><pre className="max-h-48 overflow-auto rounded-lg bg-canvas p-2 text-xs text-ink">{JSON.stringify(detail.metadata, null, 2)}</pre></dd></div>
          </dl>
        )}
      </Modal>
    </Card>
  );
}
