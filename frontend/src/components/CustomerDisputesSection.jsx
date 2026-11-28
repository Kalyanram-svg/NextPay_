import {
  AlertCircle,
  CheckCircle2,
  Clock,
  ExternalLink,
  FilePlus2,
  FolderArchive,
  Scale,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, Card, CardHeader, EmptyState, Field, Input, Spinner, Stat } from "./ui";
import api, { errorMessage } from "../services/api";
import { displayValue, label } from "../utils/fields";
import { dateTime } from "../utils/format";
import { DisputeStatusBadge } from "../pages/DisputeTracker";

const CATEGORIES = [
  "Incorrect Bill Amount",
  "Incorrect Payment Amount",
  "Incorrect Repayment Status",
  "Incorrect Credit Limit",
  "Other Financial Data Discrepancy",
];

export default function CustomerDisputesSection({ customerReference, predictionId, originalData = {} }) {
  const [data, setData] = useState({ total: 0, open: 0, resolved: 0, rejected: 0, disputes: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [createError, setCreateError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  const [form, setForm] = useState({
    disputed_field: "BILL_AMT1",
    reported_value: "",
    dispute_category: "Incorrect Bill Amount",
    description: "",
  });

  const loadDisputes = () => {
    if (!customerReference) return;
    setLoading(true);
    setError("");
    api
      .get(`/customers/${customerReference}/disputes`)
      .then((res) => {
        setData(res.data);
      })
      .catch((err) => {
        setError(errorMessage(err, "Failed to load customer disputes."));
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadDisputes();
  }, [customerReference]);

  const handleOpenCreate = () => {
    setForm({
      disputed_field: "BILL_AMT1",
      reported_value: "",
      dispute_category: "Incorrect Bill Amount",
      description: "",
    });
    setCreateError("");
    setCreateOpen(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.reported_value === "") {
      setCreateError("Customer-reported value is required.");
      return;
    }
    if (isNaN(Number(form.reported_value))) {
      setCreateError("Reported value must be numeric.");
      return;
    }
    if (form.description.trim().length < 3) {
      setCreateError("Description must be at least 3 characters.");
      return;
    }

    setSubmitting(true);
    setCreateError("");
    try {
      await api.post("/disputes", {
        customer_reference: customerReference,
        prediction_id: predictionId,
        disputed_field: form.disputed_field,
        reported_value: Number(form.reported_value),
        dispute_category: form.dispute_category,
        description: form.description.trim(),
      });
      setCreateOpen(false);
      setSuccessMsg("Dispute successfully raised for this customer.");
      loadDisputes();
    } catch (err) {
      setCreateError(errorMessage(err, "Failed to raise dispute."));
    } finally {
      setSubmitting(false);
    }
  };

  const originalVal = originalData[form.disputed_field] ?? null;

  return (
    <Card className="p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between border-b border-line pb-4">
        <div>
          <div className="flex items-center gap-2">
            <Scale className="h-5 w-5 text-primary" />
            <h3 className="text-[17px] font-semibold text-ink">Customer Data Disputes</h3>
          </div>
          <p className="mt-0.5 text-xs text-muted">
            Complaint history and officer review tracker for customer {customerReference}.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="primary" size="sm" icon={FilePlus2} onClick={handleOpenCreate}>
            Raise Data Dispute
          </Button>
          <Link
            to={`/disputes?customer=${customerReference}`}
            className="inline-flex items-center gap-1 rounded-[10px] border border-line bg-card px-3 py-1.5 text-xs font-medium text-muted hover:bg-canvas hover:text-ink"
          >
            Officer Workbench <ExternalLink className="h-3 w-3" />
          </Link>
        </div>
      </div>

      {successMsg && (
        <div className="mt-4">
          <Alert tone="success" onClose={() => setSuccessMsg("")}>
            {successMsg}
          </Alert>
        </div>
      )}

      {error && (
        <div className="mt-4">
          <Alert tone="error">{error}</Alert>
        </div>
      )}

      {/* Summary KPI Counters */}
      <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-[10px] border border-line bg-canvas p-3">
          <span className="text-xs font-medium text-muted">Total Disputes</span>
          <p className="mt-1 font-mono text-xl font-bold text-ink">{data.total}</p>
        </div>
        <div className="rounded-[10px] border border-line bg-blue-50/50 dark:bg-blue-950/20 p-3">
          <span className="text-xs font-medium text-blue-800 dark:text-blue-300">Open Disputes</span>
          <p className="mt-1 font-mono text-xl font-bold text-blue-900 dark:text-blue-200">
            {data.open}
          </p>
        </div>
        <div className="rounded-[10px] border border-line bg-emerald-50/50 dark:bg-emerald-950/20 p-3">
          <span className="text-xs font-medium text-emerald-800 dark:text-emerald-300">
            Previously Resolved
          </span>
          <p className="mt-1 font-mono text-xl font-bold text-emerald-900 dark:text-emerald-200">
            {data.resolved}
          </p>
        </div>
        <div className="rounded-[10px] border border-line bg-rose-50/50 dark:bg-rose-950/20 p-3">
          <span className="text-xs font-medium text-rose-800 dark:text-rose-300">Rejected</span>
          <p className="mt-1 font-mono text-xl font-bold text-rose-900 dark:text-rose-200">
            {data.rejected}
          </p>
        </div>
      </div>

      {/* Disputes Table */}
      <div className="mt-6">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-muted mb-3">
          Chronological Dispute History
        </h4>
        {loading ? (
          <Spinner label="Loading customer dispute history..." />
        ) : data.disputes.length === 0 ? (
          <EmptyState
            icon={Scale}
            title="No disputes recorded for this customer."
            description="If the customer reports an incorrect bill, payment, or credit limit, raise a dispute for officer review."
            action={
              <Button variant="secondary" size="sm" icon={FilePlus2} onClick={handleOpenCreate}>
                Raise Data Dispute
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto rounded-[10px] border border-line">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line bg-canvas text-[11px] font-semibold uppercase text-muted">
                <tr>
                  <th className="px-4 py-2.5">Dispute ID</th>
                  <th className="px-4 py-2.5">Disputed Field</th>
                  <th className="px-4 py-2.5">Original Value</th>
                  <th className="px-4 py-2.5">Reported Value</th>
                  <th className="px-4 py-2.5">Category</th>
                  <th className="px-4 py-2.5">Submitted</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Resolution Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.disputes.map((d) => (
                  <tr key={d.id} className="hover:bg-canvas/50">
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-primary">
                      <Link to={`/disputes?search=DSP-${String(d.id).padStart(4, "0")}`} className="hover:underline">
                        DSP-{String(d.id).padStart(4, "0")}
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      <span className="font-medium text-ink">{d.disputed_field}</span>
                      <span className="block text-[11px] text-muted">{label(d.disputed_field)}</span>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-muted">
                      {displayValue(d.disputed_field, d.original_value)}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs font-semibold text-ink">
                      {displayValue(d.disputed_field, d.reported_value)}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{d.dispute_category}</td>
                    <td className="px-4 py-3 text-xs text-muted">{dateTime(d.created_at)}</td>
                    <td className="px-4 py-3">
                      <DisputeStatusBadge status={d.status} />
                    </td>
                    <td className="px-4 py-3 text-xs text-muted max-w-xs truncate">
                      {d.review_notes ? (
                        <span>
                          {d.review_notes}
                          {d.verified_value !== null && (
                            <span className="ml-1 font-semibold text-emerald-700 dark:text-emerald-400">
                              (Verified: {displayValue(d.disputed_field, d.verified_value)})
                            </span>
                          )}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Raise Dispute Modal */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
          onClick={() => setCreateOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Raise Customer Data Dispute"
            className="w-full max-w-lg rounded-[14px] border border-line bg-card shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-line px-6 py-4">
              <div>
                <h3 className="text-base font-semibold text-ink">Raise Data Dispute</h3>
                <p className="text-xs text-muted">
                  Log customer financial dispute for customer {customerReference}.
                </p>
              </div>
              <button onClick={() => setCreateOpen(false)} className="rounded-lg p-1 text-muted hover:bg-canvas">
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4 p-6">
              {createError && <Alert tone="error">{createError}</Alert>}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Field label="Disputed Information">
                  <select
                    className="h-10 w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink focus:border-primary focus:outline-none"
                    value={form.disputed_field}
                    onChange={(e) => setForm({ ...form, disputed_field: e.target.value })}
                  >
                    {[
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
                    {originalVal !== null ? displayValue(form.disputed_field, originalVal) : "Not recorded"}
                  </div>
                </Field>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Field label="Customer-Reported Value" hint="Numeric value reported by customer">
                  <Input
                    required
                    type="number"
                    step="any"
                    placeholder="e.g. 50000"
                    value={form.reported_value}
                    onChange={(e) => setForm({ ...form, reported_value: e.target.value })}
                  />
                </Field>

                <Field label="Dispute Category">
                  <select
                    className="h-10 w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink focus:border-primary focus:outline-none"
                    value={form.dispute_category}
                    onChange={(e) => setForm({ ...form, dispute_category: e.target.value })}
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
                  placeholder="e.g. Customer reported statement discrepancy on credit card balance."
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                />
              </Field>

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" loading={submitting}>
                  Submit Dispute
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </Card>
  );
}
