import { Download, FileDown, FileSpreadsheet, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { RiskBars } from "../components/charts";
import CsvPreview from "../components/CsvPreview";
import { Alert, Button, Card, CardHeader, ClassBadge, EmptyState, PageHeader, RiskBadge, Spinner, Stat, Table } from "../components/ui";
import { useApi } from "../hooks/useApi";
import api, { downloadFile, errorMessage } from "../services/api";
import { dateTime, pct } from "../utils/format";

const MAX_MB = 5;

function Results({ upload }) {
  const [page, setPage] = useState(1);
  const preds = useApi("/predictions", { bulk_upload_id: upload.id, sort: "probability", order: "desc", page, page_size: 10 });
  const [err, setErr] = useState("");
  const dl = (path, name, params) => downloadFile(path, name, params).catch((e) => setErr(errorMessage(e)));
  const pages = preds.data ? Math.max(1, Math.ceil(preds.data.total / 10)) : 1;
  // One line per invalid field. Uploads stored before field codes existed show their original messages.
  const fieldErrors = (upload.error_rows || []).flatMap((e) =>
    (e.field_errors || e.errors.map((m) => ({ field: m.split(" ")[0], code: null, description: m })))
      .map((f, i) => ({ ...f, row_number: e.row_number, key: `${e.row_number}-${i}` })));
  return (
    <div className="space-y-6">
      {err && <Alert onClose={() => setErr("")}>{err}</Alert>}
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-[13px]" data-testid="processing-summary">
        <span>Status: <b className={upload.processing_status === "completed" ? "text-risk-low" : "text-risk-high"}>{upload.processing_status === "completed" ? "Processing completed" : "Failed – no valid rows"}</b></span>
        <span>Success rate: <b className="num">{pct(upload.success_rate)}</b></span>
        <span>Failure rate: <b className="num">{pct(upload.failure_rate)}</b></span>
        <span>Processing time: <b className="num">{upload.processing_ms == null ? "not recorded" : upload.processing_ms < 1000 ? `${upload.processing_ms} ms` : `${(upload.processing_ms / 1000).toFixed(1)} s`}</b></span>
      </div>
      <div className="grid gap-4 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="Total rows" value={upload.total_records} />
        <Stat label="Valid rows" value={upload.valid_records} tone="low" />
        <Stat label="Invalid rows" value={upload.invalid_records} tone="high" />
        <Stat label="Predictions completed" value={upload.default_count + upload.non_default_count} />
        <Stat label="Predicted defaulters" value={upload.default_count} />
        <Stat label="Predicted non-defaulters" value={upload.non_default_count} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" icon={Download} disabled={!upload.valid_records}
          onClick={() => dl("/predictions/export", `bulk_${upload.id}_results.csv`, { bulk_upload_id: upload.id })}>Download results CSV</Button>
        <Button variant="secondary" icon={Download} disabled={!upload.invalid_records}
          onClick={() => dl(`/bulk-uploads/${upload.id}/errors.csv`, `bulk_${upload.id}_invalid_rows.csv`)}>Download invalid rows</Button>
        <Button variant="secondary" icon={Download} disabled={!upload.invalid_records}
          onClick={() => dl(`/bulk-uploads/${upload.id}/error-report.csv`, `bulk_${upload.id}_error_report.csv`)}>Download error report</Button>
        <Button variant="secondary" icon={FileDown} onClick={() => dl(`/reports/bulk/${upload.id}`, `nextpay_bulk_${upload.id}.pdf`)}>PDF report</Button>
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Risk distribution" />
          <div className="p-4"><RiskBars risk={upload.risk_distribution} /></div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Prediction results" subtitle="Sorted by probability, highest first" />
          {preds.loading && !preds.data ? <Spinner /> : (
            <Table rows={preds.data?.items || []} columns={[
              { key: "customer_reference", header: "Reference", render: (r) => <Link className="font-medium text-primary" to={`/customers/${r.id}`}>{r.customer_reference}</Link> },
              { key: "p", header: "Probability", align: "right", render: (r) => pct(r.default_probability) },
              { key: "c", header: "Predicted", render: (r) => <ClassBadge value={r.predicted_class} /> },
              { key: "r", header: "Risk", render: (r) => <RiskBadge risk={r.risk_category} /> },
            ]} empty={<EmptyState title="No valid rows were predicted" />} />
          )}
          {pages > 1 && (
            <div className="flex justify-end gap-2 border-t border-line px-4 py-3">
              <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
              <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          )}
        </Card>
      </div>
      {upload.error_rows?.length > 0 && (
        <Card>
          <CardHeader title="Rows that failed validation" subtitle="These rows were not sent to the model. Row numbers match your file (row 1 is the header)." />
          <Table rowKey="key" rows={fieldErrors.slice(0, 100)} columns={[
            { key: "row_number", header: "CSV row", className: "w-24" },
            { key: "field", header: "Field", render: (r) => <span className="font-medium">{r.field}</span> },
            { key: "code", header: "Error code", render: (r) => r.code ? <code className="rounded bg-canvas px-1.5 py-0.5 text-xs">{r.code}</code> : "—" },
            { key: "description", header: "Description", render: (r) => <span className="text-risk-high">{r.description}</span> },
          ]} />
          {fieldErrors.length > 100 && <p className="px-4 py-3 text-xs text-muted">Showing 100 of {fieldErrors.length} field errors. Download the error report for all.</p>}
        </Card>
      )}
    </div>
  );
}

export default function BulkPrediction() {
  const [params, setParams] = useSearchParams();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [progress, setProgress] = useState(0);
  const [stage, setStage] = useState("");
  const [error, setError] = useState("");
  const [upload, setUpload] = useState(null);
  const history = useApi("/bulk-uploads");
  const inputRef = useRef(null);
  const selectedId = params.get("upload");

  useEffect(() => {
    if (selectedId && (!upload || String(upload.id) !== selectedId)) {
      api.get(`/bulk-uploads/${selectedId}`).then((r) => setUpload(r.data)).catch((e) => setError(errorMessage(e)));
    }
  }, [selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

  const choose = async (f) => {
    setError("");
    setStage("");
    setPreview(null);
    setFile(null);
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".csv")) return setError("Please choose a .csv file.");
    if (f.size > MAX_MB * 1024 * 1024) return setError(`File exceeds the ${MAX_MB} MB limit.`);
    // v1.2: preview + validation first; the prediction only runs after "Confirm and Run Prediction".
    setPreviewing(true);
    try {
      const body = new FormData();
      body.append("file", f);
      const { data } = await api.post("/predict/bulk/preview", body);
      setFile(f);
      setPreview(data);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPreviewing(false);
    }
  };
  const cancel = () => { setFile(null); setPreview(null); setError(""); };

  const submit = async () => {
    const body = new FormData();
    body.append("file", file);
    setError("");
    setProgress(0);
    setStage("uploading");
    try {
      const { data } = await api.post("/predict/bulk", body, {
        onUploadProgress: (e) => {
          const p = e.total ? Math.round((e.loaded / e.total) * 100) : 100;
          setProgress(p);
          // The server does not stream progress, so after upload we show a state, not a percentage.
          if (p >= 100) setStage("processing");
        },
      });
      setUpload(data);
      setParams({ upload: data.id });
      setFile(null);
      setPreview(null);
      setStage("done");
      history.reload();
    } catch (e) {
      setError(errorMessage(e));
      setStage("");
    }
  };

  return (
    <>
      <PageHeader title="Bulk Prediction" description="Score many unseen customers at once with the saved model. Uploaded data is never used to train the model."
        actions={<Button variant="secondary" icon={FileSpreadsheet} onClick={() => downloadFile("/predict/bulk/template", "nextpay_bulk_template.csv").catch((e) => setError(errorMessage(e)))}>Download CSV template</Button>} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Upload customers" subtitle={`CSV with the 23 input columns (optional customer_reference). Max ${MAX_MB} MB, 5,000 rows.`} />
          <div className="space-y-4 p-5">
            {error && <Alert onClose={() => setError("")}>{error}</Alert>}
            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); choose(e.dataTransfer.files[0]); }}
              onClick={() => inputRef.current?.click()}
              className="flex cursor-pointer flex-col items-center justify-center rounded-[12px] border-2 border-dashed border-line px-6 py-10 text-center hover:border-primary hover:bg-primary-soft/40"
            >
              <Upload className="mb-2 h-6 w-6 text-primary" />
              <p className="text-sm font-medium">{file ? file.name : "Drop a CSV here or click to browse"}</p>
              <p className="mt-1 text-xs text-muted">{file ? `${(file.size / 1024).toFixed(1)} KB` : "Values follow the original dataset coding (see template)"}</p>
              <input ref={inputRef} type="file" accept=".csv,text/csv" className="hidden" data-testid="csv-input" onChange={(e) => { choose(e.target.files[0]); e.target.value = ""; }} />
            </div>
            {stage && (
              <div data-testid="upload-stage">
                <ol className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
                  {[["uploading", "Uploading"], ["processing", "File uploaded · Processing"], ["done", "Processing completed"]].map(([k, l], i) => {
                    const order = ["uploading", "processing", "done"];
                    const state = order.indexOf(stage) > i ? "done" : order.indexOf(stage) === i ? "active" : "todo";
                    return <li key={k} className={state === "active" ? "font-semibold text-primary" : state === "done" ? "text-risk-low" : "text-muted"}>{state === "done" ? "✓ " : ""}{l}</li>;
                  })}
                </ol>
                {stage === "uploading" ? (
                  <>
                    <div className="mb-1 flex justify-between text-xs text-muted"><span>Uploading file</span><span>{progress}%</span></div>
                    <div className="h-2 rounded-full bg-canvas"><div className="h-2 rounded-full bg-primary transition-[width]" style={{ width: `${progress}%` }} /></div>
                  </>
                ) : (
                  <p className="flex items-center gap-2 text-xs text-muted"><span className="h-2 w-2 animate-pulse rounded-full bg-primary" />Server is validating rows and running the model. No live percentage is available for this step.</p>
                )}
              </div>
            )}
            {previewing && <p className="text-[13px] text-muted">Checking the file…</p>}
          </div>
        </Card>
        <Card>
          <CardHeader title="Upload history" />
          {history.loading ? <Spinner /> : history.data?.length ? (
            <ul className="max-h-80 divide-y divide-line overflow-y-auto">
              {history.data.map((u) => (
                <li key={u.id}>
                  <button onClick={() => setParams({ upload: u.id })} className={`w-full px-5 py-3 text-left hover:bg-canvas ${String(u.id) === selectedId ? "bg-primary-soft/50" : ""}`}>
                    <p className="truncate text-[13px] font-medium">{u.file_name}</p>
                    <p className="text-xs text-muted">BU-{String(u.id).padStart(5, "0")} · {u.valid_records}/{u.total_records} valid · {dateTime(u.created_at)}</p>
                  </button>
                </li>
              ))}
            </ul>
          ) : <EmptyState title="No uploads yet" />}
        </Card>
      </div>
      {preview && file && (
        <div className="mt-6"><CsvPreview preview={preview} onCancel={cancel} onConfirm={submit} busy={stage === "uploading" || stage === "processing"} /></div>
      )}
      {upload && <div className="mt-6"><h2 className="mb-4 text-base font-semibold">Results · {upload.file_name}</h2><Results key={upload.id} upload={upload} /></div>}
    </>
  );
}
