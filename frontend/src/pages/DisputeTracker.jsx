import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  ExternalLink,
  Eye,
  FileCheck,
  FilePlus2,
  Filter,
  FolderArchive,
  Inbox,
  RotateCcw,
  Scale,
  Search,
  ShieldAlert,
  X,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Stat,
} from "../components/ui";
import api, { errorMessage } from "../services/api";
import { displayValue, label } from "../utils/fields";
import { dateTime } from "../utils/format";

const CATEGORIES = [
  "Incorrect Bill Amount",
  "Incorrect Payment Amount",
  "Incorrect Repayment Status",
  "Incorrect Credit Limit",
  "Other Financial Data Discrepancy",
];

const STATUSES = ["Received", "Under Review", "Resolved", "Rejected"];

const STATUS_CONFIG = {
  Received: {
    bg: "bg-blue-100 text-blue-800 border-blue-200 dark:bg-blue-950/70 dark:text-blue-300 dark:border-blue-800",
    dot: "bg-blue-500",
  },
  "Under Review": {
    bg: "bg-amber-100 text-amber-800 border-amber-200 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-800",
    dot: "bg-amber-500",
  },
  Resolved: {
    bg: "bg-emerald-100 text-emerald-800 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-800",
    dot: "bg-emerald-500",
  },
  Rejected: {
    bg: "bg-rose-100 text-rose-800 border-rose-200 dark:bg-rose-950/70 dark:text-rose-300 dark:border-rose-800",
    dot: "bg-rose-500",
  },
};

export function DisputeStatusBadge({ status }) {
  const cfg = STATUS_CONFIG[status] || STATUS_CONFIG.Received;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cfg.bg}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} />
      {status}
    </span>
  );
}

export default function DisputeTracker() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [disputes, setDisputes] = useState([]);
  const [summary, setSummary] = useState({
    total: 0,
    received: 0,
    under_review: 0,
    resolved: 0,
    rejected: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  // Search & Filter states
  const [search, setSearch] = useState(searchParams.get("search") || "");
  const [category, setCategory] = useState(searchParams.get("category") || "");
  const [statusFilter, setStatusFilter] = useState(searchParams.get("status") || "");

  // Modal states
  const [createOpen, setCreateOpen] = useState(searchParams.get("create") === "1");
  const [selectedDispute, setSelectedDispute] = useState(null);
  const [metaFields, setMetaFields] = useState([]);

  // Form states for creating a dispute
  const [createForm, setCreateForm] = useState({
    customer_reference: searchParams.get("customer") || "",
    disputed_field: "BILL_AMT1",
    reported_value: "",
    dispute_category: "Incorrect Bill Amount",
    description: "",
  });
  const [originalLookupVal, setOriginalLookupVal] = useState(null);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [createSubmitting, setCreateSubmitting] = useState(false);
  const [createError, setCreateError] = useState("");

  // Workbench update state
  const [workbenchNotes, setWorkbenchNotes] = useState("");
  const [workbenchStatus, setWorkbenchStatus] = useState("");
  const [workbenchVerified, setWorkbenchVerified] = useState("");
  const [workbenchSaving, setWorkbenchSaving] = useState(false);

  // Fetch summary and meta fields on mount
  useEffect(() => {
    api
      .get("/disputes/meta/fields")
      .then((res) => {
        setMetaFields(res.data.supported_fields || []);
      })
      .catch(() => {});
  }, []);

  const loadData = () => {
    setLoading(true);
    setError("");
    const params = {};
    if (search.trim()) params.search = search.trim();
    if (category) params.category = category;
    if (statusFilter) params.status = statusFilter;

    Promise.all([
      api.get("/disputes", { params }),
      api.get("/disputes/summary"),
    ])
      .then(([disputesRes, summaryRes]) => {
        setDisputes(disputesRes.data.items || []);
        setSummary(summaryRes.data);
      })
      .catch((err) => {
        setError(errorMessage(err, "Failed to load dispute data."));
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadData();
  }, [search, category, statusFilter]);

  // Lookup customer original field when customer reference or field changes in create modal
  useEffect(() => {
    if (!createOpen || !createForm.customer_reference.trim()) {
      setOriginalLookupVal(null);
      return;
    }
    const timer = setTimeout(() => {
      setLookupLoading(true);
      api
        .get("/predictions", {
          params: { search: createForm.customer_reference.trim(), page_size: 1 },
        })
        .then((res) => {
          const pred = res.data.items?.[0];
          if (pred) {
            // fetch full prediction to get original_input_data
            return api.get(`/predictions/${pred.id}`).then((fullRes) => {
              const originalData = fullRes.data.original_input_data || {};
              const val = originalData[createForm.disputed_field];
              setOriginalLookupVal(val !== undefined ? val : null);
            });
          } else {
            setOriginalLookupVal(null);
          }
        })
        .catch(() => setOriginalLookupVal(null))
        .finally(() => setLookupLoading(false));
    }, 300);

    return () => clearTimeout(timer);
  }, [createOpen, createForm.customer_reference, createForm.disputed_field]);

  const handleOpenCreate = (customerRef = "") => {
    setCreateForm({
      customer_reference: customerRef || "",
      disputed_field: "BILL_AMT1",
      reported_value: "",
      dispute_category: "Incorrect Bill Amount",
      description: "",
    });
    setCreateError("");
    setCreateOpen(true);
  };

  const handleCreateSubmit = async (e) => {
    e.preventDefault();
    if (!createForm.customer_reference.trim()) {
      setCreateError("Customer ID / Reference is required.");
      return;
    }
    if (createForm.reported_value === "") {
      setCreateError("Customer-reported value is required.");
      return;
    }
    if (isNaN(Number(createForm.reported_value))) {
      setCreateError("Reported value must be a valid number.");
      return;
    }
    if (createForm.description.trim().length < 3) {
      setCreateError("Please provide a description of at least 3 characters.");
      return;
    }

    setCreateSubmitting(true);
    setCreateError("");
    try {
      await api.post("/disputes", {
        customer_reference: createForm.customer_reference.trim(),
        disputed_field: createForm.disputed_field,
        reported_value: Number(createForm.reported_value),
        dispute_category: createForm.dispute_category,
        description: createForm.description.trim(),
      });
      setCreateOpen(false);
      setSuccessMsg("Dispute successfully recorded and placed in Received queue.");
      loadData();
    } catch (err) {
      setCreateError(errorMessage(err, "Failed to submit dispute."));
    } finally {
      setCreateSubmitting(false);
    }
  };

  const handleOpenDetails = (d) => {
    setSelectedDispute(d);
    setWorkbenchStatus(d.status);
    setWorkbenchNotes(d.review_notes || "");
    setWorkbenchVerified(d.verified_value !== null ? String(d.verified_value) : "");
  };

  const handleSaveWorkbench = async () => {
    if (!selectedDispute) return;
    setWorkbenchSaving(true);
    try {
      const payload = {
        status: workbenchStatus,
        review_notes: workbenchNotes.trim(),
      };
      if (workbenchStatus === "Resolved" && workbenchVerified !== "") {
        payload.verified_value = Number(workbenchVerified);
      }
      const res = await api.patch(`/disputes/${selectedDispute.id}`, payload);
      setSelectedDispute(res.data);
      setSuccessMsg(`Dispute DSP-${String(res.data.id).padStart(4, "0")} successfully updated.`);
      loadData();
    } catch (err) {
      alert(errorMessage(err, "Failed to update dispute."));
    } finally {
      setWorkbenchSaving(false);
    }
  };

  const handleResetFilters = () => {
    setSearch("");
    setCategory("");
    setStatusFilter("");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Credit Data Dispute & Correction Tracker"
        description="Review, investigate and track customer credit data disputes. Managed by authorized Customer Credit Data Dispute Officers."
        actions={
          <Button
            variant="primary"
            icon={FilePlus2}
            onClick={() => handleOpenCreate()}
          >
            Raise Data Dispute
          </Button>
        }
      />

      {successMsg && (
        <Alert tone="success" onClose={() => setSuccessMsg("")}>
          {successMsg}
        </Alert>
      )}

      {error && <Alert tone="error">{error}</Alert>}

      {/* Stakeholder Identity Banner */}
      <div className="flex flex-col gap-2 rounded-[12px] border border-line bg-gradient-to-r from-blue-50/60 to-indigo-50/40 p-4 dark:from-slate-800/40 dark:to-slate-800/20 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <div className="rounded-lg bg-primary/10 p-2 text-primary dark:bg-primary/20">
            <Scale className="h-5 w-5" />
          </div>
          <div>
            <h4 className="text-sm font-semibold text-ink">
              Stakeholder: Customer Credit Data Dispute Officer
            </h4>
            <p className="text-xs text-muted">
              Records reported discrepancies, verifies historical statements, and audits corrections without overwriting prediction records.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 text-xs font-medium text-primary">
          <ShieldAlert className="h-4 w-4" /> Original Data Protected
        </div>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
        <Stat
          label="Total Disputes"
          value={summary.total}
          icon={FolderArchive}
          tone="primary"
          sub="All logged records"
        />
        <Stat
          label="Received"
          value={summary.received}
          icon={Inbox}
          tone="primary"
          sub="Awaiting investigation"
        />
        <Stat
          label="Under Review"
          value={summary.under_review}
          icon={Clock}
          tone="ink"
          sub="In active examination"
        />
        <Stat
          label="Resolved"
          value={summary.resolved}
          icon={CheckCircle2}
          tone="low"
          sub="Verified & concluded"
        />
        <Stat
          label="Rejected"
          value={summary.rejected}
          icon={XCircle}
          tone="high"
          sub="Unsubstantiated"
        />
      </div>

      {/* Filters and Search Bar */}
      <Card className="p-4">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div className="flex flex-1 flex-col gap-3 sm:flex-row sm:items-center">
            <div className="relative min-w-[240px] flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by Dispute ID (DSP-...) or Customer ID..."
                className="h-10 w-full rounded-[10px] border border-line bg-canvas pl-9 pr-3 text-sm focus:border-primary focus:bg-card focus:outline-none"
              />
            </div>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="h-10 rounded-[10px] border border-line bg-canvas px-3 text-sm text-ink focus:border-primary focus:bg-card focus:outline-none"
            >
              <option value="">All Categories</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-10 rounded-[10px] border border-line bg-canvas px-3 text-sm text-ink focus:border-primary focus:bg-card focus:outline-none"
            >
              <option value="">All Statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          {(search || category || statusFilter) && (
            <Button
              variant="secondary"
              size="sm"
              icon={RotateCcw}
              onClick={handleResetFilters}
            >
              Reset
            </Button>
          )}
        </div>
      </Card>

      {/* Disputes Table */}
      <Card>
        {loading ? (
          <Spinner label="Loading dispute records..." />
        ) : disputes.length === 0 ? (
          <EmptyState
            icon={Scale}
            title="No customer disputes have been recorded yet."
            description="Once a financial data discrepancy is reported, it will appear here for review."
            action={
              <Button
                variant="primary"
                size="sm"
                icon={FilePlus2}
                onClick={() => handleOpenCreate()}
              >
                Raise First Dispute
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line bg-canvas/50 text-[12px] font-semibold uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-5 py-3.5">Dispute ID</th>
                  <th className="px-5 py-3.5">Customer ID</th>
                  <th className="px-5 py-3.5">Disputed Field</th>
                  <th className="px-5 py-3.5">Original Value</th>
                  <th className="px-5 py-3.5">Reported Value</th>
                  <th className="px-5 py-3.5">Category</th>
                  <th className="px-5 py-3.5">Submitted Date</th>
                  <th className="px-5 py-3.5">Status</th>
                  <th className="px-5 py-3.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {disputes.map((d) => (
                  <tr key={d.id} className="hover:bg-canvas/40 transition-colors">
                    <td className="px-5 py-3.5 font-mono text-xs font-semibold text-primary">
                      DSP-{String(d.id).padStart(4, "0")}
                    </td>
                    <td className="px-5 py-3.5 font-medium text-ink">
                      <Link
                        to={`/customers/${d.prediction_id || d.customer_reference}`}
                        className="hover:text-primary hover:underline"
                      >
                        {d.customer_reference}
                      </Link>
                    </td>
                    <td className="px-5 py-3.5">
                      <span className="font-medium text-ink">{d.disputed_field}</span>
                      <span className="block text-[11px] text-muted">
                        {label(d.disputed_field)}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 font-mono text-xs text-muted">
                      {displayValue(d.disputed_field, d.original_value)}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-xs font-semibold text-ink">
                      {displayValue(d.disputed_field, d.reported_value)}
                    </td>
                    <td className="px-5 py-3.5 text-xs text-muted">
                      {d.dispute_category}
                    </td>
                    <td className="px-5 py-3.5 text-xs text-muted">
                      {dateTime(d.created_at)}
                    </td>
                    <td className="px-5 py-3.5">
                      <DisputeStatusBadge status={d.status} />
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <Button
                        variant="secondary"
                        size="sm"
                        icon={Eye}
                        onClick={() => handleOpenDetails(d)}
                      >
                        View Details
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* MODAL 1: Raise Data Dispute */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
          onClick={() => setCreateOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Raise Data Dispute"
            className="w-full max-w-lg rounded-[14px] border border-line bg-card shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-line px-6 py-4">
              <div>
                <h3 className="text-base font-semibold text-ink">Raise Data Dispute</h3>
                <p className="text-xs text-muted">
                  Log customer financial dispute for officer review.
                </p>
              </div>
              <button
                onClick={() => setCreateOpen(false)}
                className="rounded-lg p-1 text-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleCreateSubmit} className="space-y-4 p-6">
              {createError && <Alert tone="error">{createError}</Alert>}

              <Field
                label="Customer ID (Customer Reference)"
                hint="Enter the customer reference of an existing prediction."
              >
                <Input
                  required
                  placeholder="e.g. CUST-10492 or Taiwanese UCI ID"
                  value={createForm.customer_reference}
                  onChange={(e) =>
                    setCreateForm({ ...createForm, customer_reference: e.target.value })
                  }
                />
              </Field>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Field label="Disputed Information">
                  <select
                    className="h-10 w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink focus:border-primary focus:outline-none"
                    value={createForm.disputed_field}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, disputed_field: e.target.value })
                    }
                  >
                    {metaFields.length > 0
                      ? metaFields.map((f) => (
                          <option key={f} value={f}>
                            {f} ({label(f)})
                          </option>
                        ))
                      : [
                          "LIMIT_BAL",
                          "PAY_0",
                          "PAY_2",
                          "PAY_3",
                          "PAY_4",
                          "PAY_5",
                          "PAY_6",
                          "BILL_AMT1",
                          "BILL_AMT2",
                          "BILL_AMT3",
                          "BILL_AMT4",
                          "BILL_AMT5",
                          "BILL_AMT6",
                          "PAY_AMT1",
                          "PAY_AMT2",
                          "PAY_AMT3",
                          "PAY_AMT4",
                          "PAY_AMT5",
                          "PAY_AMT6",
                        ].map((f) => (
                          <option key={f} value={f}>
                            {f} ({label(f)})
                          </option>
                        ))}
                  </select>
                </Field>

                <Field label="Original Recorded Value">
                  <div className="flex h-10 items-center rounded-[10px] border border-line bg-canvas px-3 font-mono text-sm text-muted">
                    {lookupLoading
                      ? "Looking up..."
                      : originalLookupVal !== null
                      ? displayValue(createForm.disputed_field, originalLookupVal)
                      : "Enter customer ID first"}
                  </div>
                </Field>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Field
                  label="Customer-Reported Value"
                  hint="Numeric value reported by customer"
                >
                  <Input
                    required
                    type="number"
                    step="any"
                    placeholder="e.g. 50000 or -1"
                    value={createForm.reported_value}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, reported_value: e.target.value })
                    }
                  />
                </Field>

                <Field label="Dispute Category">
                  <select
                    className="h-10 w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink focus:border-primary focus:outline-none"
                    value={createForm.dispute_category}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, dispute_category: e.target.value })
                    }
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>

              <Field
                label="Complaint Description"
                hint="Provide a brief explanation of why the customer disputes this entry."
              >
                <textarea
                  required
                  rows={3}
                  className="w-full rounded-[10px] border border-line bg-card p-3 text-sm text-ink placeholder:text-muted focus:border-primary focus:outline-none"
                  placeholder="e.g. Customer provided bank statement showing payment of NT$ 25,000 made on Sept 14th instead of recorded 0."
                  value={createForm.description}
                  onChange={(e) =>
                    setCreateForm({ ...createForm, description: e.target.value })
                  }
                />
              </Field>

              <div className="rounded-[10px] border border-line bg-canvas p-3 text-xs text-muted">
                <strong className="text-ink">Data Preservation Notice:</strong> Creating a dispute
                records the complaint independently. It does not alter stored predictions, feature
                engineering, or model inputs.
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => setCreateOpen(false)}
                >
                  Cancel
                </Button>
                <Button type="submit" variant="primary" loading={createSubmitting}>
                  Submit Dispute
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 2: Dispute Details & Investigation Workbench */}
      {selectedDispute && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
          onClick={() => setSelectedDispute(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Dispute Details"
            className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-[14px] border border-line bg-card shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Header */}
            <div className="flex items-center justify-between border-b border-line px-6 py-4">
              <div className="flex items-center gap-3">
                <span className="font-mono text-base font-bold text-primary">
                  DSP-{String(selectedDispute.id).padStart(4, "0")}
                </span>
                <DisputeStatusBadge status={selectedDispute.status} />
              </div>
              <button
                onClick={() => setSelectedDispute(null)}
                className="rounded-lg p-1 text-muted hover:bg-canvas"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="space-y-6 p-6">
              {/* Customer & Field Metadata Grid */}
              <div className="grid grid-cols-2 gap-4 rounded-[12px] border border-line bg-canvas p-4 sm:grid-cols-4">
                <div>
                  <span className="text-[11px] font-semibold uppercase text-muted">Customer ID</span>
                  <Link
                    to={`/customers/${selectedDispute.prediction_id || selectedDispute.customer_reference}`}
                    className="flex items-center gap-1 font-semibold text-ink hover:text-primary"
                  >
                    {selectedDispute.customer_reference}
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                </div>
                <div>
                  <span className="text-[11px] font-semibold uppercase text-muted">Disputed Field</span>
                  <p className="font-semibold text-ink">{selectedDispute.disputed_field}</p>
                  <p className="text-[11px] text-muted">{label(selectedDispute.disputed_field)}</p>
                </div>
                <div>
                  <span className="text-[11px] font-semibold uppercase text-muted">Category</span>
                  <p className="text-xs font-medium text-ink">{selectedDispute.dispute_category}</p>
                </div>
                <div>
                  <span className="text-[11px] font-semibold uppercase text-muted">Submitted</span>
                  <p className="text-xs text-muted">{dateTime(selectedDispute.created_at)}</p>
                </div>
              </div>

              {/* Value Comparison Card */}
              <div className="rounded-[12px] border border-line p-4">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted">
                  Discrepancy Comparison
                </h4>
                <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-3 sm:items-center">
                  <div className="rounded-lg bg-canvas p-3">
                    <span className="text-xs text-muted">Original Recorded Value</span>
                    <p className="mt-1 font-mono text-base font-semibold text-ink">
                      {displayValue(selectedDispute.disputed_field, selectedDispute.original_value)}
                    </p>
                  </div>
                  <div className="flex justify-center text-muted">
                    <ArrowRight className="h-5 w-5 rotate-90 sm:rotate-0" />
                  </div>
                  <div className="rounded-lg bg-primary-soft/40 p-3">
                    <span className="text-xs font-medium text-primary">Customer-Reported Value</span>
                    <p className="mt-1 font-mono text-base font-bold text-ink">
                      {displayValue(selectedDispute.disputed_field, selectedDispute.reported_value)}
                    </p>
                  </div>
                </div>
              </div>

              {/* Complaint Description */}
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted">
                  Customer Stated Reason
                </h4>
                <p className="mt-1.5 rounded-[10px] border border-line bg-canvas/40 p-3 text-sm text-ink">
                  {selectedDispute.description}
                </p>
              </div>

              {/* Investigation Workbench */}
              <div className="space-y-4 rounded-[12px] border border-line bg-canvas/20 p-4">
                <div className="flex items-center justify-between">
                  <h4 className="text-sm font-semibold text-ink">
                    Officer Investigation Workbench
                  </h4>
                  <span className="text-xs text-muted">
                    Last modified: {dateTime(selectedDispute.updated_at)}
                  </span>
                </div>

                {/* Status Selection Buttons */}
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink">
                    Update Complaint Resolution Status:
                  </label>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {STATUSES.map((st) => (
                      <button
                        key={st}
                        type="button"
                        onClick={() => setWorkbenchStatus(st)}
                        className={`rounded-[10px] border px-3 py-2 text-xs font-medium transition-colors ${
                          workbenchStatus === st
                            ? "border-primary bg-primary text-white shadow-sm"
                            : "border-line bg-card text-muted hover:bg-canvas hover:text-ink"
                        }`}
                      >
                        {st}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Verified Value if Resolved */}
                {workbenchStatus === "Resolved" && (
                  <div className="rounded-[10px] border border-emerald-200 bg-emerald-50/50 p-3 dark:border-emerald-900 dark:bg-emerald-950/20">
                    <label className="mb-1 block text-xs font-semibold text-emerald-900 dark:text-emerald-300">
                      Verified Correction Value (Optional):
                    </label>
                    <input
                      type="number"
                      step="any"
                      placeholder="e.g. verified value from formal bank statement"
                      value={workbenchVerified}
                      onChange={(e) => setWorkbenchVerified(e.target.value)}
                      className="h-9 w-full rounded-lg border border-emerald-300 bg-card px-3 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                    <p className="mt-1 text-[11px] text-emerald-800 dark:text-emerald-400">
                      Note: Customer-reported value is not treated as verified automatically. Enter only after reviewing supporting bank records.
                    </p>
                  </div>
                )}

                {/* Investigation Notes */}
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink">
                    Investigation & Review Notes:
                  </label>
                  <textarea
                    rows={3}
                    value={workbenchNotes}
                    onChange={(e) => setWorkbenchNotes(e.target.value)}
                    placeholder="Record notes on supporting documents checked, bank statement verification, or reasons for resolution/rejection..."
                    className="w-full rounded-[10px] border border-line bg-card p-3 text-sm text-ink placeholder:text-muted focus:border-primary focus:outline-none"
                  />
                </div>

                {/* Resolution & Reviewer Info */}
                {selectedDispute.reviewed_by && (
                  <div className="flex items-center gap-2 text-xs text-muted">
                    <FileCheck className="h-4 w-4 text-primary" />
                    <span>
                      Reviewed by:{" "}
                      <strong>
                        {selectedDispute.reviewer_name || selectedDispute.reviewer_email || "Authorized Officer"}
                      </strong>
                      {selectedDispute.resolved_at && ` on ${dateTime(selectedDispute.resolved_at)}`}
                    </span>
                  </div>
                )}
              </div>

              {/* Actions */}
              <div className="flex justify-end gap-2 border-t border-line pt-4">
                <Button variant="secondary" onClick={() => setSelectedDispute(null)}>
                  Close
                </Button>
                <Button
                  variant="primary"
                  loading={workbenchSaving}
                  onClick={handleSaveWorkbench}
                >
                  Save Investigation
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
