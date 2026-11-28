// v1.2 CSV preview shown BEFORE the bulk prediction runs. The checks come from the backend
// (/api/predict/bulk/preview), which uses the same rules as the real upload. Nothing is predicted here.
import { AlertTriangle, CheckCircle2, FileSpreadsheet, XCircle } from "lucide-react";
import { Button, Card, CardHeader } from "./ui";

function Check({ ok, warn, children }) {
  const Icon = ok ? CheckCircle2 : warn ? AlertTriangle : XCircle;
  return (
    <li className={`flex items-start gap-2 ${ok ? "text-risk-low" : warn ? "text-risk-medium-ink" : "text-risk-high"}`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" /><span className="text-ink">{children}</span>
    </li>
  );
}

export default function CsvPreview({ preview: p, onCancel, onConfirm, busy }) {
  const readable = p.readable && !p.file_errors.some((e) => /empty|could not be read/.test(e));
  return (
    <Card data-testid="csv-preview">
      <CardHeader title="Preview before prediction" subtitle="Check the file below. Nothing has been sent to the model yet." />
      <div className="space-y-4 p-5">
        <dl className="grid grid-cols-2 gap-3 text-[13px] sm:grid-cols-4">
          <div><dt className="text-muted">File name</dt><dd className="flex items-center gap-1.5 truncate font-medium"><FileSpreadsheet className="h-4 w-4 shrink-0 text-primary" />{p.file_name}</dd></div>
          <div><dt className="text-muted">Data rows</dt><dd className="num font-medium">{p.total_rows}</dd></div>
          <div><dt className="text-muted">Columns</dt><dd className="num font-medium">{p.total_columns}</dd></div>
          <div><dt className="text-muted">Rows that will be predicted</dt><dd className="num font-medium">{p.valid_rows}</dd></div>
        </dl>
        <ul className="space-y-1.5 text-[13px]" data-testid="preview-checks">
          <Check ok={readable}>{readable ? "File is readable CSV" : "File cannot be read"}</Check>
          {readable && <Check ok={p.total_rows > 0}>{p.total_rows > 0 ? `File contains ${p.total_rows} data row${p.total_rows === 1 ? "" : "s"}` : "File has no data rows"}</Check>}
          {readable && <Check ok={p.missing_columns.length === 0}>{p.missing_columns.length === 0 ? "All 23 required columns are present" : `Missing required columns: ${p.missing_columns.join(", ")}`}</Check>}
          {readable && p.unexpected_columns.length > 0 && <Check>Unexpected columns: {p.unexpected_columns.join(", ")} (remove ID or target columns; use the template)</Check>}
          {readable && <Check ok={p.empty_rows === 0 && p.blank_lines === 0} warn>
            {p.empty_rows === 0 && p.blank_lines === 0 ? "No empty rows" : `${p.blank_lines} blank line(s) will be ignored; ${p.empty_rows} row(s) with no values will be reported as invalid`}
          </Check>}
          {readable && p.file_errors.length === 0 && <Check ok={p.invalid_rows === 0} warn={p.valid_rows > 0}>
            {p.invalid_rows === 0 ? "All values are valid numbers and categories" : `${p.invalid_rows} row(s) have invalid values and will NOT be predicted; they will be listed in the error report`}
          </Check>}
        </ul>
        {p.file_errors.length > 0 && (
          <div className="rounded-[10px] border border-alert-error-line bg-alert-error-bg px-3.5 py-3 text-[13px] text-risk-high-ink" role="alert">
            <p className="font-semibold">This file can't be processed yet:</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-5">{p.file_errors.map((e) => <li key={e}>{e}</li>)}</ul>
            <p className="mt-1">Fix the file (the CSV template shows the exact columns) and choose it again.</p>
          </div>
        )}
        {p.sample_errors.length > 0 && (
          <div className="overflow-x-auto">
            <p className="mb-1 text-[13px] font-medium">Problems found (first {p.sample_errors.length})</p>
            <table className="w-full text-left text-xs">
              <thead><tr className="border-b border-line text-muted"><th className="py-1.5 pr-3">Row</th><th className="pr-3">Field</th><th className="pr-3">Code</th><th>Description</th></tr></thead>
              <tbody>{p.sample_errors.map((e, i) => (
                <tr key={i} className="border-b border-line"><td className="num py-1.5 pr-3">{e.row_number}</td><td className="pr-3 font-medium">{e.field}</td><td className="pr-3"><code>{e.code}</code></td><td className="text-risk-high">{e.description}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        {p.columns.length > 0 && (
          <div>
            <p className="mb-1 text-[13px] font-medium">First {p.preview_rows.length} row{p.preview_rows.length === 1 ? "" : "s"}</p>
            <div className="max-h-72 overflow-auto rounded-[10px] border border-line">
              <table className="w-full whitespace-nowrap text-left text-xs" data-testid="preview-table">
                <thead className="sticky top-0 bg-canvas"><tr>{p.columns.map((c) => <th key={c} className="px-2.5 py-1.5 font-medium text-muted">{c}</th>)}</tr></thead>
                <tbody>{p.preview_rows.map((r, i) => (
                  <tr key={i} className="border-t border-line">{p.columns.map((c) => <td key={c} className="num px-2.5 py-1.5">{r[c] ?? ""}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel Upload</Button>
          <Button onClick={onConfirm} disabled={!p.can_proceed} loading={busy}>Confirm and Run Prediction</Button>
        </div>
      </div>
    </Card>
  );
}
