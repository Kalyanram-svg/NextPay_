import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const get = vi.fn();
const post = vi.fn();
const put = vi.fn();
const downloadFile = vi.fn(() => Promise.resolve());
vi.mock("../services/api", async () => {
  const actual = await vi.importActual("../services/api");
  return { ...actual, default: { get: (...a) => get(...a), post: (...a) => post(...a), put: (...a) => put(...a), patch: vi.fn(), delete: vi.fn() },
    downloadFile: (...a) => downloadFile(...a) };
});

import App from "../App";
import { AuthProvider } from "../context/AuthContext";
import Login from "../pages/Login";
import Settings from "../pages/Settings";
import { tokenStore } from "../services/api";
import { FIELD_HELP } from "../utils/fields";

const USER = { id: 1, email: "u@x.dev", full_name: "User One", role: "USER", created_at: "2026-11-18T06:00:00Z" };
const INPUT = { LIMIT_BAL: 80000, SEX: 2, EDUCATION: 2, MARRIAGE: 1, AGE: 31, PAY_0: 2, PAY_2: 2, PAY_3: 0, PAY_4: 0, PAY_5: 0, PAY_6: -1,
  BILL_AMT1: 76500, BILL_AMT2: 74100, BILL_AMT3: 70250, BILL_AMT4: 52000, BILL_AMT5: 48900, BILL_AMT6: 10200,
  PAY_AMT1: 0, PAY_AMT2: 3000, PAY_AMT3: 2500, PAY_AMT4: 2000, PAY_AMT5: 1800, PAY_AMT6: 1500 };
const REC = { id: 7, customer_reference: "CUST-A", default_probability: 0.8348, predicted_class: 1, risk_category: "High", threshold_used: 0.5,
  model_name: "Random Forest + SMOTENC", model_version_label: "1.0.0", bulk_upload_id: null, created_at: "2026-11-18T07:00:00Z",
  original_input_data: INPUT, engineered_features: { NUM_DELAYED_MONTHS: 2 }, explanation: { base_value: 0.5, contributions: [{ feature: "PAY_0", value: 0.09 }] } };
const SUGG = { suggestions: [{ code: "REPAYMENT_DELAYS", icon: "clock", severity: "high", title: "Repayment delays",
  text: "Review recent repayment delays and ensure outstanding dues are addressed on time.", evidence: "Payment was late in 2 of 6 months (September, August)." }],
  positive_message: null, disclaimer: "These suggestions are rule-based observations of the entered values.", source: "rule_based" };
const OUTCOME = { prediction_id: 7, customer_reference: "CUST-A", prediction_date: REC.created_at, predicted_class: 1, default_probability: 0.8348,
  risk_category: "High", actual_outcome: "PENDING", actual_outcome_label: "Pending", note: null, last_updated: null, recorded: false, prediction_correct: null };
const HISTORY = { customer_reference: "CUST-A", records: [
  { id: 5, created_at: "2026-09-10T06:00:00Z", default_probability: 0.24, risk_category: "Low", predicted_class: 0, actual_outcome: "PAID", is_current: false },
  { id: 6, created_at: "2026-10-10T06:00:00Z", default_probability: 0.54, risk_category: "Medium", predicted_class: 1, actual_outcome: "PENDING", is_current: false },
  { id: 7, created_at: REC.created_at, default_probability: 0.8348, risk_category: "High", predicted_class: 1, actual_outcome: "PENDING", is_current: true }] };

let routes;
beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  tokenStore.set("test-demo-token", true);
  localStorage.clear();
  routes = {
    "/auth/me": USER, "/predictions": { items: [{ ...REC, reference_record_count: 3 }], total: 1, page: 1, page_size: 20 },
    "/predictions/7": REC, "/predictions/7/suggestions": SUGG, "/predictions/7/outcome": OUTCOME, "/predictions/7/history": HISTORY,
    "/audit-logs": { items: [], total: 0 }, "/bulk-uploads": [],
  };
  get.mockImplementation((url) => (url in routes ? Promise.resolve({ data: routes[url] }) : Promise.reject({ response: { status: 404, data: { detail: "Not found" } } })));
});
const renderAt = (path) => render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /></AuthProvider></MemoryRouter>);
const loggedIn = () => tokenStore.set("tok");

describe("sign-in page", () => {
  it("toggles password visibility without changing the login request", async () => {
    routes["/auth/me"] = { ...USER, role: "ADMIN" };
    post.mockResolvedValueOnce({ data: { access_token: "tok", expires_in: 1800 } });
    render(<MemoryRouter><AuthProvider><Login adminOnly /></AuthProvider></MemoryRouter>);
    const pw = await screen.findByLabelText("Password");
    expect(screen.getByTestId("auth-shell")).toHaveClass("np-auth");
    await userEvent.type(pw, "Secret123!");
    expect(pw).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(pw).toHaveAttribute("type", "text");
    expect(pw).toHaveValue("Secret123!");
    await userEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(pw).toHaveAttribute("type", "password");
    await userEvent.type(screen.getByLabelText("Email"), "u@x.dev");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(post).toHaveBeenCalledWith("/auth/login", { email: "u@x.dev", password: "Secret123!" });
  });

  it("theme stays on the pre-login pages only", async () => {
    loggedIn();
    renderAt("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
    expect(screen.queryByTestId("auth-shell")).not.toBeInTheDocument();
    expect(document.querySelector("[class*=\"2563EB\"], [class*=\"np-auth\"]")).toBeNull(); // no sign-in styling inside the app
  });
});

describe("risk assessment", () => {
  beforeEach(loggedIn);
  it("explains all 23 input fields", async () => {
    renderAt("/risk-assessment");
    await screen.findByRole("heading", { level: 1, name: "Risk Assessment" });
    expect(Object.keys(FIELD_HELP)).toHaveLength(23);
    for (const text of new Set(Object.values(FIELD_HELP))) expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  });

  it("shows suggestions directly below the prediction result", async () => {
    post.mockResolvedValueOnce({ data: REC });
    renderAt("/risk-assessment");
    await screen.findByRole("heading", { level: 1, name: "Risk Assessment" });
    for (const [k, v] of Object.entries(INPUT)) {
      const el = document.getElementById(k);
      el.tagName === "SELECT" ? await userEvent.selectOptions(el, String(v)) : await userEvent.type(el, String(v));
    }
    await userEvent.click(screen.getByRole("button", { name: "Predict default" }));
    const card = await screen.findByTestId("risk-suggestions");
    expect(await within(card).findByText("Review recent repayment delays and ensure outstanding dues are addressed on time.")).toBeInTheDocument();
    expect(within(card).getByText(/Rule-based observations/)).toBeInTheDocument();
    const result = screen.getByText("Prediction result").closest("[class*='rounded']");
    expect(result.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(card.compareDocumentPosition(screen.getByText("Why this estimate?")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows a positive message when nothing is flagged", async () => {
    routes["/predictions/7/suggestions"] = { ...SUGG, suggestions: [], positive_message: "No significant risk indicators were found." };
    renderAt("/customers/7");
    expect(await screen.findByText("No significant risk indicators were found.")).toBeInTheDocument();
  });
});

describe("customer details", () => {
  beforeEach(loggedIn);
  it("records an actual outcome", async () => {
    put.mockResolvedValueOnce({ data: { ...OUTCOME, actual_outcome: "DEFAULTED", actual_outcome_label: "Actually defaulted", recorded: true,
      last_updated: "2026-11-19T07:00:00Z", prediction_correct: true } });
    renderAt("/customers/7");
    const card = await screen.findByTestId("outcome-tracker");
    expect(await within(card).findByTestId("actual-outcome")).toHaveTextContent("Pending");
    expect(within(card).getByText("Never recorded")).toBeInTheDocument();
    await userEvent.selectOptions(within(card).getByLabelText("Update actual outcome"), "DEFAULTED");
    await userEvent.click(within(card).getByRole("button", { name: "Save outcome" }));
    expect(put).toHaveBeenCalledWith("/predictions/7/outcome", { outcome: "DEFAULTED", note: null });
    expect(await within(card).findByText("Prediction correct")).toBeInTheDocument();
  });

  it("shows the prediction history oldest first, and an empty message for a single record", async () => {
    renderAt("/customers/7");
    const h = await screen.findByTestId("prediction-history");
    const items = await within(h).findAllByRole("listitem");
    expect(items.map((li) => li.textContent.match(/\d+\.\d%/)[0])).toEqual(["24.0%", "54.0%", "83.5%"]);
    expect(items[2]).toHaveAttribute("data-current", "true");
    expect(within(h).getByText("Actual: Paid successfully")).toBeInTheDocument();
  });

  it("explains when there is no earlier history", async () => {
    routes["/predictions/7/history"] = { customer_reference: "CUST-A", records: [HISTORY.records[2]] };
    renderAt("/customers/7");
    expect(await screen.findByText("No earlier predictions for this customer")).toBeInTheDocument();
  });

  it("downloads the Customer Risk Summary and links to the simulator", async () => {
    renderAt("/customers/7");
    await userEvent.click(await screen.findByRole("button", { name: "Download Customer Risk Summary" }));
    expect(downloadFile).toHaveBeenCalledWith("/reports/customer/7/summary", "nextpay_risk_summary_CUST-A.pdf");
    await userEvent.click(screen.getByRole("button", { name: "Simulate changes" }));
    expect(await screen.findByRole("heading", { level: 1, name: "What-if Risk Simulator" })).toBeInTheDocument();
  });
});

describe("what-if simulator", () => {
  beforeEach(loggedIn);
  it("simulates with the edited inputs, labels the result and never calls the saving endpoint", async () => {
    post.mockResolvedValueOnce({ data: { simulated: true, stored: false,
      original: { prediction_id: 7, default_probability: 0.8348, predicted_class: 1, risk_category: "High", threshold_used: 0.5 },
      simulation: { default_probability: 0.31, predicted_class: 0, risk_category: "Medium", threshold_used: 0.5 },
      probability_change: -0.5248, changed_fields: [{ field: "PAY_0", original: 2, simulated: -1 }], note: "Simulated prediction from the existing model. It is not saved." } });
    renderAt("/what-if?id=7");
    expect(await screen.findByTestId("original-card")).toHaveTextContent("83.5%");
    await userEvent.selectOptions(screen.getByLabelText("Repayment status · September"), "-1");
    expect(screen.getByText(/1 field changed/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Simulate" }));
    const sent = post.mock.calls[0];
    expect(sent[0]).toBe("/predict/simulate");
    expect(sent[1]).toEqual({ prediction_id: 7, inputs: { ...INPUT, PAY_0: -1 } });
    const sim = await screen.findByTestId("simulated-card");
    expect(sim).toHaveTextContent("Simulated prediction (not saved)");
    expect(sim).toHaveTextContent("31.0%");
    expect(screen.getByTestId("sim-comparison")).toHaveTextContent("83.5%");
    expect(post).not.toHaveBeenCalledWith("/predict", expect.anything());
  });

  it("asks for a customer first", async () => {
    renderAt("/what-if");
    expect(await screen.findByText("Select a customer to start")).toBeInTheDocument();
  });
});

describe("bulk CSV preview", () => {
  beforeEach(loggedIn);
  const base = { readable: true, total_columns: 24, blank_lines: 0, empty_rows: 0, missing_columns: [], unexpected_columns: [], error_summary: [] };
  it("shows the preview and runs the prediction only after confirmation", async () => {
    post.mockResolvedValueOnce({ data: { ...base, file_name: "ok.csv", total_rows: 12, columns: ["customer_reference", "LIMIT_BAL"],
      preview_rows: [{ customer_reference: "R-1", LIMIT_BAL: "50000" }], file_errors: [], valid_rows: 12, invalid_rows: 0, sample_errors: [], can_proceed: true } });
    renderAt("/bulk-prediction");
    await userEvent.upload(await screen.findByTestId("csv-input"), new File(["x"], "ok.csv", { type: "text/csv" }));
    const p = await screen.findByTestId("csv-preview");
    expect(p).toHaveTextContent("ok.csv");
    expect(within(screen.getByTestId("preview-table")).getByText("R-1")).toBeInTheDocument();
    expect(screen.getByTestId("preview-checks")).toHaveTextContent("All 23 required columns are present");
    expect(post).toHaveBeenCalledTimes(1); // preview only
    expect(post.mock.calls[0][0]).toBe("/predict/bulk/preview");
    await userEvent.click(screen.getByRole("button", { name: "Cancel Upload" }));
    expect(screen.queryByTestId("csv-preview")).not.toBeInTheDocument();
    expect(post).toHaveBeenCalledTimes(1);
  });

  it("blocks invalid files and explains what to fix", async () => {
    post.mockResolvedValueOnce({ data: { ...base, file_name: "bad.csv", total_rows: 1, total_columns: 2, columns: ["LIMIT_BAL", "SEX"],
      preview_rows: [{ LIMIT_BAL: "1", SEX: "1" }], missing_columns: ["AGE", "PAY_0"], file_errors: ["Missing required columns: AGE, PAY_0"],
      valid_rows: 0, invalid_rows: 0, sample_errors: [], can_proceed: false } });
    renderAt("/bulk-prediction");
    await userEvent.upload(await screen.findByTestId("csv-input"), new File(["x"], "bad.csv", { type: "text/csv" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Missing required columns: AGE, PAY_0");
    expect(screen.getByRole("button", { name: "Confirm and Run Prediction" })).toBeDisabled();
  });
});

describe("informational and empty states", () => {
  beforeEach(loggedIn);
  it("explains that model metrics are historical", async () => {
    routes["/model/metrics"] = { source: "x", metrics: { accuracy: 0.78, precision: 0.5, recall: 0.55, f1_score: 0.52, roc_auc: 0.77, pr_auc: 0.53, balanced_accuracy: 0.7, specificity: 0.85 },
      threshold: 0.5, test_rows: 6000, confusion_matrix: { tn: 3969, fp: 704, fn: 603, tp: 724 }, confusion_matrix_source: "x", unavailable: {} };
    routes["/model/info"] = { model_name: "RF", model_version: "1.0.0", saved_threshold: 0.5, feature_names: [], raw_features: [], engineered_features: [], artifact_checksum: "ef00",
      metadata: { estimator_class: "RandomForestClassifier", estimator_params: {}, pipeline_steps: [], sklearn_version_saved: "1.8.0", sklearn_version_runtime: "1.8.0" } };
    renderAt("/model-insights");
    const card = await screen.findByTestId("about-metrics");
    expect(card).toHaveTextContent("About Model Evaluation Metrics");
    expect(card).toHaveTextContent("These metrics are not live accuracy measurements of current customer predictions.");
    expect(screen.getByText("78.0%")).toBeInTheDocument(); // historical value still shown, unchanged
  });

  it("shows a clean empty state on Overview and Analytics when there are no predictions", async () => {
    routes["/predictions"] = { items: [], total: 0, page: 1, page_size: 1 };
    renderAt("/");
    expect(await screen.findByText("No prediction data available yet.")).toBeInTheDocument();
    expect(screen.getByText(/Once customer risk assessments are completed/)).toBeInTheDocument();
    expect(screen.queryByText("Total customers analysed")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Analytics" }));
    expect(await screen.findByText("No prediction data available yet.")).toBeInTheDocument();
    expect(screen.queryByText("0.0%")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Go to Risk Assessment" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Risk Assessment" })).toBeInTheDocument();
  });

  it("shows no misleading accuracy when no outcome is verified", async () => {
    routes["/analytics/risk-distribution"] = { risk: { Low: 0, Medium: 0, High: 1 }, classes: { default: 1, no_default: 0 }, probability_histogram: [] };
    routes["/analytics/trends"] = [];
    routes["/analytics/period-comparison"] = { current: { total: 1, predicted_default: 1, predicted_non_default: 0, default_rate: 1, no_default_rate: 0, average_probability: 0.83 }, previous: null, note: "x" };
    routes["/analytics/outcomes"] = { total_predictions: 1, pending: 1, verified: 0, actual_defaults: 0, successful_payments: 0, correct: 0, incorrect: 0, verified_accuracy: null, note: "x" };
    renderAt("/analytics");
    const card = await screen.findByTestId("outcome-summary");
    expect(card).toHaveTextContent("—");
    expect(card).toHaveTextContent("No outcomes have been verified yet");
  });

  it("explains the threshold in Settings component", async () => {
    routes["/settings"] = { app: { name: "CreditShield AI", version: "1.2.0", about: "x" }, risk_bands: { low_max: 0.3, medium_max: 0.6 },
      threshold: { saved: 0.5, active: 0.5, override: null }, user: USER };
    render(<MemoryRouter><AuthProvider><Settings /></AuthProvider></MemoryRouter>);
    const t = await screen.findByTestId("threshold-explanation");
    expect(t).toHaveTextContent("Current value: 0.5");
    expect(t).toHaveTextContent("Lower threshold: more customers are classified as likely to default");
    expect(t).toHaveTextContent("Higher threshold: fewer customers are classified as likely to default");
    expect(t).toHaveTextContent("does not retrain or change the model");
  });
});

describe("customers page", () => {
  beforeEach(loggedIn);
  it("shows the latest prediction per customer by default and can show all records", async () => {
    renderAt("/customers");
    expect(await screen.findByText("3 predictions")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/predictions", { params: expect.objectContaining({ latest_only: true }) });
    expect(screen.getByText("Latest prediction")).toBeInTheDocument();
    expect(screen.getByText("Predicted outcome")).toBeInTheDocument();
    expect(screen.getByText("18 Nov 2026")).toHaveClass("font-semibold");
    await userEvent.click(screen.getByRole("button", { name: "All records" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("/predictions", { params: expect.objectContaining({ latest_only: false }) }));
  });

  it("offers the risk summary on the Reports page", async () => {
    renderAt("/reports");
    await userEvent.click(await screen.findByRole("button", { name: "Download Customer Risk Summary for CUST-A" }));
    expect(downloadFile).toHaveBeenCalledWith("/reports/customer/7/summary", "nextpay_risk_summary_CUST-A.pdf");
  });
});
