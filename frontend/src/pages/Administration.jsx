// Admin-only page. Every request goes to /api/admin/* (403 for non-admins on the backend).
// Shows application-wide aggregates and account information - never other users' customer records.
import { AlertTriangle, ShieldHalf, Upload, Users } from "lucide-react";
import { useState } from "react";
import AuditTable from "../components/AuditTable";
import HealthPanel from "../components/HealthPanel";
import { RiskBars, TrendLine } from "../components/charts";
import DatePresets, { EMPTY_RANGE, rangeParams } from "../components/DatePresets";
import { Alert, Button, Card, CardHeader, Input, Modal, PageHeader, Spinner, Stat, Table } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useApi } from "../hooks/useApi";
import api, { errorMessage } from "../services/api";
import { RISK_COLORS, dateTime, pct } from "../utils/format";
import { IntegrityCard, VersionHistory } from "./ModelInsights";

const TABS = [["overview", "Application overview"], ["users", "Users"], ["audit", "System audit log"], ["model", "Health, model & integrity"]];

function Overview() {
  const [picker, setPicker] = useState(EMPTY_RANGE);
  const [granularity, setGranularity] = useState("day");
  const { data, error, loading } = useApi("/admin/overview", { ...rangeParams(picker), granularity });
  if (error) return <Alert>{error}</Alert>;
  if (loading && !data) return <Spinner />;
  const c = data.predictions.current;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted"><span className="mr-1.5 rounded-md bg-primary-soft px-1.5 py-0.5 font-medium text-primary">All users</span>Aggregated totals only. Individual customer records stay private to their owners.</p>
        <DatePresets value={picker} onChange={setPicker} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Predictions (all users)" value={c.total} icon={Users} sub={data.predictions.previous ? `Previous period: ${data.predictions.previous.total}` : " "} />
        <Stat label="Default predicted" value={pct(c.default_rate)} icon={AlertTriangle} tone="high" sub={`${c.predicted_default} predictions`} />
        <Stat label="Registered users" value={data.users.total} icon={ShieldHalf} tone="ink" sub={`${data.users.active} active · ${data.users.admins} admin · ${data.users.with_predictions} with predictions`} />
        <Stat label="Bulk uploads" value={data.bulk_uploads} icon={Upload} tone="ink"
          sub={<span className={data.model.loaded ? "text-risk-low" : "text-risk-high"}>Model {data.model.loaded ? "loaded" : "NOT loaded"} · integrity {data.model.integrity_status || "unknown"}</span>} />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Application-wide risk distribution" />
          <div className="p-4"><RiskBars risk={c.risk} /></div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Prediction activity (all users)" action={
            <div className="flex rounded-[10px] border border-line p-0.5 text-xs">
              {[["day", "Daily"], ["week", "Weekly"], ["month", "Monthly"]].map(([g, l]) => (
                <button key={g} onClick={() => setGranularity(g)} className={`rounded-lg px-2.5 py-1 ${granularity === g ? "bg-primary-soft font-medium text-primary" : "text-muted"}`}>{l}</button>
              ))}
            </div>} />
          <div className="p-4"><TrendLine data={data.trends} lines={[{ key: "total", name: "Predictions" }, { key: "defaults", name: "Predicted default", color: RISK_COLORS.High }]} /></div>
        </Card>
      </div>
    </>
  );
}

function UsersTab({ me }) {
  const [search, setSearch] = useState("");
  const { data, error, loading, reload } = useApi("/admin/users", { search });
  const [confirm, setConfirm] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const apply = async () => {
    setBusy(true);
    try {
      await api.patch(`/admin/users/${confirm.id}/status`, { is_active: !confirm.is_active });
      setMsg({ tone: "success", text: `${confirm.email} ${confirm.is_active ? "deactivated" : "reactivated"}.` });
      reload();
    } catch (e) {
      setMsg({ tone: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  };
  return (
    <Card>
      <CardHeader title="Registered users" subtitle="Basic account information only. Admin accounts are created with scripts/create_admin.py."
        action={<Input aria-label="Search users" placeholder="Search email or name…" className="h-9 w-56" value={search} onChange={(e) => setSearch(e.target.value)} />} />
      {msg && <div className="p-4 pb-0"><Alert tone={msg.tone} onClose={() => setMsg(null)}>{msg.text}</Alert></div>}
      {error ? <div className="p-4"><Alert>{error}</Alert></div> : loading && !data ? <Spinner /> : (
        <Table rows={data} columns={[
          { key: "email", header: "User", render: (u) => <span><span className="font-medium">{u.full_name || "—"}</span><span className="block text-xs text-muted">{u.email}</span></span> },
          { key: "role", header: "Role", render: (u) => <span className={`rounded-md px-2 py-0.5 text-xs font-semibold ${u.role === "ADMIN" ? "bg-primary-soft text-primary" : "bg-canvas text-muted"}`}>{u.role}</span> },
          { key: "is_active", header: "Status", render: (u) => <span className={u.is_active ? "text-risk-low" : "text-risk-high"}>{u.is_active ? "Active" : "Deactivated"}</span> },
          { key: "prediction_count", header: "Predictions", align: "right" },
          { key: "created_at", header: "Created", render: (u) => dateTime(u.created_at) },
          { key: "last_login_at", header: "Last login", render: (u) => dateTime(u.last_login_at) },
          { key: "action", header: "", align: "right", render: (u) => u.id === me ? <span className="text-xs text-muted">You</span> : (
            <Button size="sm" variant={u.is_active ? "danger" : "secondary"} onClick={() => setConfirm(u)}>{u.is_active ? "Deactivate" : "Reactivate"}</Button>
          ) },
        ]} />
      )}
      <Modal open={!!confirm} title={confirm?.is_active ? "Deactivate account?" : "Reactivate account?"} onClose={() => setConfirm(null)}
        footer={<><Button variant="secondary" onClick={() => setConfirm(null)}>Cancel</Button><Button variant={confirm?.is_active ? "danger" : "primary"} loading={busy} onClick={apply}>Confirm</Button></>}>
        {confirm?.is_active
          ? <><b className="text-ink">{confirm?.email}</b> will be signed out immediately and cannot log in until reactivated. Their records are kept.</>
          : <><b className="text-ink">{confirm?.email}</b> will be able to log in again.</>}
      </Modal>
    </Card>
  );
}

export default function Administration() {
  const { user } = useAuth();
  const [tab, setTab] = useState("overview");
  const users = useApi("/admin/users");
  const meId = user?.id ?? null;
  return (
    <>
      <PageHeader title="Administration" description="Application-wide monitoring, user accounts and system audit logs. Available to Admins only." />
      <div className="mb-6 flex gap-1 overflow-x-auto border-b border-line" role="tablist">
        {TABS.map(([id, l]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium ${tab === id ? "border-primary text-primary" : "border-transparent text-muted hover:text-ink"}`}>{l}</button>
        ))}
      </div>
      {tab === "overview" && <Overview />}
      {tab === "users" && <UsersTab me={meId} />}
      {tab === "audit" && <AuditTable endpoint="/admin/audit-logs" admin users={users.data || []} />}
      {tab === "model" && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <div className="space-y-6"><HealthPanel title="System health" /><IntegrityCard /></div>
          <VersionHistory />
        </div>
      )}
    </>
  );
}
