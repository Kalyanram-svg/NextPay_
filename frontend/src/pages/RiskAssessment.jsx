import { Gauge, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Explanation, ResultSummary } from "../components/PredictionResult";
import RiskSuggestions from "../components/RiskSuggestions";
import { Alert, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Select } from "../components/ui";
import api, { errorMessage } from "../services/api";
import {
  BILL_KEYS, EDUCATION_OPTIONS, SAMPLE_FORM, FIELD_HELP, MARRIAGE_OPTIONS, MONTHS, PAY_AMT_KEYS, PAY_STATUS_KEYS,
  PAY_STATUS_OPTIONS, SEX_OPTIONS, toPayload, validateCustomer,
} from "../utils/fields";

function Section({ title, subtitle, children }) {
  return (
    <Card>
      <CardHeader title={title} subtitle={subtitle} />
      <div className="grid gap-4 p-5 sm:grid-cols-2 xl:grid-cols-3">{children}</div>
    </Card>
  );
}

export default function RiskAssessment() {
  const [form, setForm] = useState(() => ({ ...SAMPLE_FORM }));
  const [errors, setErrors] = useState({});
  const [result, setResult] = useState(null);
  const [apiError, setApiError] = useState("");
  const [loading, setLoading] = useState(false);

  const set = (k) => (e) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    if (errors[k]) setErrors((x) => ({ ...x, [k]: undefined }));
  };
  const num = (k, lbl, hint, extra = {}) => (
    <Field key={k} label={lbl} htmlFor={k} hint={hint} error={errors[k]}>
      <Input id={k} type="number" inputMode="numeric" step="1" value={form[k]} onChange={set(k)} error={errors[k]} {...extra} />
    </Field>
  );
  const sel = (k, lbl, options, hint) => (
    <Field key={k} label={lbl} htmlFor={k} hint={hint} error={errors[k]}>
      <Select id={k} options={options} value={form[k]} onChange={set(k)} error={errors[k]} />
    </Field>
  );

  const submit = async (e) => {
    e.preventDefault();
    const v = validateCustomer(form);
    setErrors(v);
    setApiError("");
    if (Object.keys(v).length) {
      setApiError(`Please correct ${Object.keys(v).length} highlighted field(s).`);
      return;
    }
    setLoading(true);
    try {
      const { data } = await api.post("/predict", toPayload(form));
      setResult(data);
      window.scrollTo?.({ top: 0, behavior: "smooth" });
    } catch (err) {
      setApiError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const reset = () => {
    setForm({ ...SAMPLE_FORM });
    setErrors({});
    setResult(null);
    setApiError("");
  };

  return (
    <>
      <PageHeader
        title="Risk Assessment"
        description="Enter a customer's credit profile. The saved Random Forest pipeline estimates the probability of default next month; amounts are in NT$, following the original dataset."
      />
      <div className="mb-5 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-950 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-100">
        <p className="font-semibold">Sample values are pre-filled</p>
        <p className="mt-1">These illustrative values help you try the Risk Assessment form. They are not real customer data. You can edit any field before selecting Predict default. Reset restores these sample values.</p>
      </div>
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <form onSubmit={submit} className="space-y-5" noValidate aria-label="Customer financial information">
          {apiError && <Alert onClose={() => setApiError("")}>{apiError}</Alert>}
          <Section title="1. Customer information" subtitle="Demographic and credit details">
            <Field label="Customer reference (optional)" htmlFor="customer_reference" hint="Generated automatically if left blank" error={errors.customer_reference}>
              <Input id="customer_reference" value={form.customer_reference} onChange={set("customer_reference")} placeholder="e.g. CUST-1042" error={errors.customer_reference} />
            </Field>
            {num("LIMIT_BAL", "Credit limit (NT$)", FIELD_HELP.LIMIT_BAL, { min: 1 })}
            {num("AGE", "Age (years)", FIELD_HELP.AGE, { min: 18, max: 100 })}
            {sel("SEX", "Sex", SEX_OPTIONS, FIELD_HELP.SEX)}
            {sel("EDUCATION", "Education", EDUCATION_OPTIONS, FIELD_HELP.EDUCATION)}
            {sel("MARRIAGE", "Marital status", MARRIAGE_OPTIONS, FIELD_HELP.MARRIAGE)}
          </Section>
          <Section title="2. Repayment status" subtitle="Monthly repayment status, most recent month first">
            {PAY_STATUS_KEYS.map((k, i) => sel(k, `${MONTHS[i]} (${k})`, PAY_STATUS_OPTIONS, FIELD_HELP[k]))}
          </Section>
          <Section title="3. Billing information" subtitle="Bill statement amount per month (negative = credit balance)">
            {BILL_KEYS.map((k, i) => num(k, `${MONTHS[i]} bill (NT$)`, FIELD_HELP[k]))}
          </Section>
          <Section title="4. Previous payment information" subtitle="Amount paid toward each month's bill">
            {PAY_AMT_KEYS.map((k, i) => num(k, `${MONTHS[i]} payment (NT$)`, FIELD_HELP[k], { min: 0 }))}
          </Section>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" icon={Gauge} loading={loading}>{loading ? "Predicting…" : "Predict default"}</Button>
            <Button type="button" variant="secondary" icon={RotateCcw} onClick={reset} disabled={loading}>Reset</Button>
          </div>
        </form>
        <div className="space-y-5 xl:sticky xl:top-4 xl:self-start">
          {result ? (
            <>
              <ResultSummary p={result} />
              <RiskSuggestions predictionId={result.id} />
              <Explanation explanation={result.explanation} />
              <Link className="block text-center text-[13px] font-medium text-primary" to={`/customers/${result.id}`}>Open saved record →</Link>
            </>
          ) : (
            <Card>
              <EmptyState icon={Gauge} title="No prediction yet" description="Complete all four sections and select Predict default. Every result is saved to your customer records." />
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
