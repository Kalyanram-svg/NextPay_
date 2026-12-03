// Customer input definitions, following the UCI dataset's encoding conventions.
export const MONTHS = ["September", "August", "July", "June", "May", "April"];
export const PAY_STATUS_KEYS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"];
export const BILL_KEYS = [1, 2, 3, 4, 5, 6].map((i) => `BILL_AMT${i}`);
export const PAY_AMT_KEYS = [1, 2, 3, 4, 5, 6].map((i) => `PAY_AMT${i}`);

export const SEX_OPTIONS = [
  { value: 1, label: "Male" },
  { value: 2, label: "Female" },
];
export const EDUCATION_OPTIONS = [
  { value: 1, label: "Graduate school" },
  { value: 2, label: "University" },
  { value: 3, label: "High school" },
  { value: 4, label: "Others" },
];
export const MARRIAGE_OPTIONS = [
  { value: 1, label: "Married" },
  { value: 2, label: "Single" },
  { value: 3, label: "Others" },
];
export const PAY_STATUS_OPTIONS = [
  { value: -2, label: "-2 · No consumption" },
  { value: -1, label: "-1 · Paid in full" },
  { value: 0, label: "0 · Revolving credit (min. paid)" },
  ...[1, 2, 3, 4, 5, 6, 7, 8].map((m) => ({ value: m, label: `${m} · Payment delayed ${m} month${m > 1 ? "s" : ""}${m === 8 ? "+" : ""}` })),
];

export const LABELS = {
  LIMIT_BAL: "Credit limit",
  SEX: "Sex",
  EDUCATION: "Education",
  MARRIAGE: "Marital status",
  AGE: "Age",
  ...Object.fromEntries(PAY_STATUS_KEYS.map((k, i) => [k, `Repayment status · ${MONTHS[i]}`])),
  ...Object.fromEntries(BILL_KEYS.map((k, i) => [k, `Bill amount · ${MONTHS[i]}`])),
  ...Object.fromEntries(PAY_AMT_KEYS.map((k, i) => [k, `Amount paid · ${MONTHS[i]}`])),
  AVG_BILL_AMT: "Average bill (6 mo)",
  MAX_BILL_AMT: "Maximum bill (6 mo)",
  TOTAL_PAY_AMT: "Total paid (6 mo)",
  NUM_DELAYED_MONTHS: "Months with a delay",
  MAX_REPAY_DELAY: "Longest repayment delay",
  CREDIT_UTIL_RATIO: "Credit utilisation (Sep)",
  PAY_TO_BILL_RATIO: "Payment-to-bill ratio (Sep)",
  NONPOSITIVE_BILL: "Zero/negative bill (Sep)",
  BILL_CHANGE: "Bill change (Sep − Aug)",
  AVG_CREDIT_UTIL_RATIO: "Average utilisation (6 mo)",
  TOTAL_DELAY_SEVERITY: "Total delay severity",
  PAYMENT_CHANGE: "Payment change (Sep − Aug)",
};

export const label = (key) => LABELS[key] || key;

export function displayValue(key, value) {
  if (value == null) return "—";
  const opts = { SEX: SEX_OPTIONS, EDUCATION: EDUCATION_OPTIONS, MARRIAGE: MARRIAGE_OPTIONS }[key];
  if (opts) return opts.find((o) => o.value === value)?.label || `Code ${value}`;
  if (PAY_STATUS_KEYS.includes(key)) return PAY_STATUS_OPTIONS.find((o) => o.value === value)?.label || String(value);
  if (/RATIO/.test(key)) return `${(value * 100).toFixed(1)}%`;
  if (/BILL|PAY_AMT|LIMIT_BAL|PAYMENT_CHANGE/.test(key) && key !== "NONPOSITIVE_BILL")
    return `NT$ ${Number(value).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
  if (key === "NONPOSITIVE_BILL") return value ? "Yes" : "No";
  return Number.isInteger(value) ? String(value) : Number(value).toFixed(2);
}

// Illustrative sample profile shown when Risk Assessment first opens.
// These values are for demonstration only, not a real customer record or financial advice.
export const SAMPLE_FORM = {
  customer_reference: "",
  LIMIT_BAL: "200000",
  SEX: "2",
  EDUCATION: "2",
  MARRIAGE: "1",
  AGE: "35",
  PAY_0: "0",
  PAY_2: "0",
  PAY_3: "-1",
  PAY_4: "0",
  PAY_5: "0",
  PAY_6: "-1",
  BILL_AMT1: "50000",
  BILL_AMT2: "48000",
  BILL_AMT3: "46000",
  BILL_AMT4: "44000",
  BILL_AMT5: "42000",
  BILL_AMT6: "40000",
  PAY_AMT1: "5000",
  PAY_AMT2: "5000",
  PAY_AMT3: "6000",
  PAY_AMT4: "5000",
  PAY_AMT5: "5000",
  PAY_AMT6: "7000",
};

// Kept as an alias for any other frontend code that imports EMPTY_FORM.
export const EMPTY_FORM = SAMPLE_FORM;

/** Client-side validation mirroring the backend rules. Returns {field: message}. */
export function validateCustomer(form) {
  const e = {};
  const int = (k) => /^-?\d+$/.test(String(form[k]).trim());
  const need = (k) => {
    if (String(form[k]).trim() === "") {
      e[k] = "Required";
      return false;
    }
    if (!int(k)) {
      e[k] = "Enter a whole number";
      return false;
    }
    return true;
  };
  if (need("LIMIT_BAL") && (+form.LIMIT_BAL < 1 || +form.LIMIT_BAL > 10_000_000)) e.LIMIT_BAL = "Between 1 and 10,000,000";
  if (need("AGE") && (+form.AGE < 18 || +form.AGE > 100)) e.AGE = "Between 18 and 100";
  ["SEX", "EDUCATION", "MARRIAGE", ...PAY_STATUS_KEYS].forEach((k) => need(k));
  BILL_KEYS.forEach((k) => {
    if (need(k) && Math.abs(+form[k]) > 10_000_000) e[k] = "Between −10,000,000 and 10,000,000";
  });
  PAY_AMT_KEYS.forEach((k) => {
    if (need(k) && (+form[k] < 0 || +form[k] > 10_000_000)) e[k] = "Between 0 and 10,000,000";
  });
  if (form.customer_reference && !/^[A-Za-z0-9_.-]{1,64}$/.test(form.customer_reference))
    e.customer_reference = "Letters, digits, - _ . only (max 64)";
  return e;
}

export function toPayload(form) {
  const out = {};
  Object.entries(form).forEach(([k, v]) => {
    if (k === "customer_reference") {
      if (String(v).trim()) out[k] = String(v).trim();
    } else out[k] = parseInt(v, 10);
  });
  return out;
}

// v1.2: plain-English help for each of the 23 model inputs (meanings follow the UCI dataset).
// Names, order, types and validation rules are unchanged - this is help text only.
const STATUS_HELP = (month) =>
  `Was the ${month} payment on time? -1 = paid in full, 0 = minimum paid, 1–8 = months late (e.g. 2 = two months late).`;
export const FIELD_HELP = {
  LIMIT_BAL: "The maximum amount of credit available to the customer, including any supplementary cards. Example: 80000.",
  SEX: "The customer's sex as recorded in the original dataset.",
  EDUCATION: "The highest level of education the customer has completed.",
  MARRIAGE: "The customer's marital status.",
  AGE: "The customer's age in years (18–100). Example: 35.",
  ...Object.fromEntries(PAY_STATUS_KEYS.map((k, i) => [k, STATUS_HELP(MONTHS[i])])),
  ...Object.fromEntries(BILL_KEYS.map((k, i) => [k,
    `The total amount billed to the customer on the ${MONTHS[i]} statement. Can be negative if the customer had a credit balance. Example: 25000.`])),
  ...Object.fromEntries(PAY_AMT_KEYS.map((k, i) => [k,
    `How much the customer paid towards the ${MONTHS[i]} bill. Use 0 if nothing was paid. Example: 2000.`])),
};
