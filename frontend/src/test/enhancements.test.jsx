import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const get = vi.fn();
const post = vi.fn();
const put = vi.fn();
const patch = vi.fn();
const downloadFile = vi.fn(() => Promise.resolve());
vi.mock("../services/api", async () => {
  const actual = await vi.importActual("../services/api");
  return {
    ...actual,
    default: { get: (...a) => get(...a), post: (...a) => post(...a), put: (...a) => put(...a), patch: (...a) => patch(...a), delete: vi.fn() },
    downloadFile: (...a) => downloadFile(...a),
  };
});

import App from "../App";
import { AuthProvider } from "../context/AuthContext";
import AuditLogs from "../pages/AuditLogs";
import Settings from "../pages/Settings";
import { tokenStore } from "../services/api";

export const USER = { id: 1, email: "u@x.dev", full_name: "User One", role: "USER", created_at: "2026-11-18T06:00:00Z" };
const INPUT = { LIMIT_BAL: 80000, SEX: 2, EDUCATION: 2, MARRIAGE: 1, AGE: 31, PAY_0: 2, PAY_2: 2, PAY_3: 0, PAY_4: 0, PAY_5: 0, PAY_6: -1,
  BILL_AMT1: 76500, BILL_AMT2: 74100, BILL_AMT3: 70250, BILL_AMT4: 52000, BILL_AMT5: 48900, BILL_AMT6: 10200,
  PAY_AMT1: 0, PAY_AMT2: 3000, PAY_AMT3: 2500, PAY_AMT4: 2000, PAY_AMT5: 1800, PAY_AMT6: 1500 };
const ENG = { AVG_BILL_AMT: 55325, MAX_BILL_AMT: 76500, TOTAL_PAY_AMT: 10800, NUM_DELAYED_MONTHS: 2, MAX_REPAY_DELAY: 2, CREDIT_UTIL_RATIO: 0.956,
  PAY_TO_BILL_RATIO: 0, NONPOSITIVE_BILL: 0, BILL_CHANGE: 2400, AVG_CREDIT_UTIL_RATIO: 0.69, TOTAL_DELAY_SEVERITY: 4, PAYMENT_CHANGE: -3000 };
const rec = (id, ref, p, cls, risk, input = INPUT) => ({ id, customer_reference: ref, default_probability: p, predicted_class: cls, risk_category: risk,
  threshold_used: 0.5, model_name: "Random Forest + SMOTENC", model_version_label: "1.0.0", bulk_upload_id: null, created_at: "2026-11-18T07:00:00Z",
  original_input_data: input, engineered_features: ENG, explanation: null });
const A = rec(7, "CUST-A", 0.8348, 1, "High");
const B = rec(8, "CUST-B", 0.12, 0, "Low", { ...INPUT, PAY_0: -1, AGE: 45 });

let routes;
beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  localStorage.clear();
  tokenStore.set("tok");
  routes = {
    "/auth/me": USER,
    "/predictions": { items: [A, B], total: 2, page: 1, page_size: 20 },
    "/predictions/7": A, "/predictions/8": B,
    "/predictions/compare": { customers: [{ ...A, reference_record: { index: 1, count: 1 } }, { ...B, reference_record: { index: 2, count: 3 } }],
      probability_difference: 0.12 - 0.8348, differences: ["PAY_0", "AGE", "predicted_class", "risk_category"] },
    "/analytics/risk-distribution": { risk: { Low: 1, Medium: 0, High: 1 }, classes: { default: 1, no_default: 1 }, probability_histogram: [] },
    "/analytics/trends": [],
    "/analytics/period-comparison": { current: { total: 2, predicted_default: 1, predicted_non_default: 1, default_rate: 0.5, no_default_rate: 0.5, average_probability: 0.47 },
      previous: { total: 1, default_rate: 1, no_default_rate: 0, average_probability: 0.8 }, previous_range: { start: "2026-11-05", end: "2026-11-11" },
      change: { total: 1, average_probability: -0.4 } },
    "/audit-logs": { items: [], total: 0 },
  };
  get.mockImplementation((url) => (url in routes ? Promise.resolve({ data: routes[url] }) : Promise.reject({ response: { status: 404, data: { detail: "Not found" } } })));
});

const renderAt = (path) => render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /></AuthProvider></MemoryRouter>);

describe("customer comparison", () => {
  it("compares two ticked records using stored data and highlights differences", async () => {
    renderAt("/customers");
    await userEvent.click(await screen.findByLabelText("Select CUST-A"));
    await userEvent.click(screen.getByLabelText("Select CUST-B"));
    await userEvent.click(screen.getByRole("button", { name: /Compare customers \(2 selected\)/ }));
    expect(await screen.findByText("4 compared fields differ", { exact: false })).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/predictions/compare", { params: { ids: "7,8" } });
    expect(post).not.toHaveBeenCalled(); // no new prediction
    expect(screen.getByText("CUST-B (record 2 of 3)")).toBeInTheDocument();
    const ageRow = screen.getAllByText("Age").map((el) => el.closest("tr")).find(Boolean);
    expect(ageRow).toHaveAttribute("data-differs", "true");
    expect(within(ageRow).getByText("45")).toBeInTheDocument();
    const sexRow = screen.getByText("Credit limit").closest("tr");
    expect(sexRow).not.toHaveAttribute("data-differs");
  });

  it("lets the user search and pick records, with an empty state first", async () => {
    renderAt("/customers");
    await userEvent.click(await screen.findByRole("button", { name: /^Compare customers$/ }));
    expect(screen.getByText("Select two customers to compare")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search customer A"), "CUST");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/predictions", { params: { search: "CUST", page_size: 8 } }));
    const listA = screen.getByLabelText("Search customer A").closest("div").parentElement;
    await userEvent.click(await within(listA).findByText("CUST-A"));
    const listB = screen.getByLabelText("Search customer B").closest("div").parentElement;
    expect(within(listB).queryByText("CUST-A")).not.toBeInTheDocument(); // can't pick the same record twice
    await userEvent.click(await within(listB).findByText("CUST-B"));
    expect(await screen.findByText(/compared fields differ/)).toBeInTheDocument();
  });

  it("shows the API error when a record is not found", async () => {
    routes["/predictions/compare"] = undefined;
    delete routes["/predictions/compare"];
    renderAt("/customers");
    await userEvent.click(await screen.findByLabelText("Select CUST-A"));
    await userEvent.click(screen.getByLabelText("Select CUST-B"));
    await userEvent.click(screen.getByRole("button", { name: /Compare customers/ }));
    expect(await screen.findByText("Not found")).toBeInTheDocument();
  });
});

describe("analytics date filters", () => {
  it("sends presets and custom ranges to every analytics request", async () => {
    renderAt("/analytics");
    expect(await screen.findByText("Default predicted")).toBeInTheDocument();
    expect(screen.getByText("Application predictions")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Date range"), "last_7_days");
    await waitFor(() => {
      for (const url of ["/analytics/risk-distribution", "/analytics/period-comparison"])
        expect(get).toHaveBeenCalledWith(url, { params: { preset: "last_7_days" } });
      expect(get).toHaveBeenCalledWith("/analytics/trends", { params: { preset: "last_7_days", granularity: "day" } });
    });
    await userEvent.click(screen.getByRole("button", { name: "Weekly" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("/analytics/trends", { params: { preset: "last_7_days", granularity: "week" } }));
    await userEvent.selectOptions(screen.getByLabelText("Date range"), "custom");
    await userEvent.type(screen.getByLabelText("Start date"), "2026-11-01");
    await userEvent.type(screen.getByLabelText("End date"), "2026-11-10");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/analytics/period-comparison", { params: { start: "2026-11-01", end: "2026-11-10" } }));
  });

  it("shows previous-period comparison values", async () => {
    renderAt("/analytics");
    expect(await screen.findByText(/▲ 100.0% vs previous/)).toBeInTheDocument();
  });
});

describe("bulk upload reporting", () => {
  it("shows honest stages, rates, duration and field-level errors with a separate report download", async () => {
    routes["/bulk-uploads"] = [];
    routes["/predictions"] = { items: [], total: 0, page: 1, page_size: 10 };
    post.mockResolvedValueOnce({ data: { file_name: "mixed.csv", readable: true, total_rows: 3, total_columns: 24, columns: ["customer_reference"], preview_rows: [], blank_lines: 0, empty_rows: 0, missing_columns: [], unexpected_columns: [], file_errors: [], valid_rows: 2, invalid_rows: 1, error_summary: [], sample_errors: [], can_proceed: true } });
    post.mockResolvedValueOnce({ data: { id: 4, file_name: "mixed.csv", total_records: 4, valid_records: 2, invalid_records: 2,
      default_count: 1, non_default_count: 1, processing_status: "completed", processing_ms: 840, success_rate: 0.5, failure_rate: 0.5,
      created_at: "2026-11-18T07:00:00Z", risk_distribution: { Low: 1, Medium: 0, High: 1 },
      error_rows: [{ row_number: 3, errors: ["x", "y"], data: {}, field_errors: [
        { field: "AGE", code: "INVALID_TYPE", description: "AGE must be a number (got 'x')", value: "x" },
        { field: "SEX", code: "INVALID_CATEGORY", description: "SEX must be one of [1, 2] (got 7)", value: "7" }] }] } });
    renderAt("/bulk-prediction");
    await userEvent.upload(await screen.findByTestId("csv-input"), new File(["a"], "mixed.csv", { type: "text/csv" }));
    await userEvent.click(await screen.findByRole("button", { name: "Confirm and Run Prediction" }));
    const summary = await screen.findByTestId("processing-summary");
    expect(summary).toHaveTextContent("Processing completed");
    expect(summary).toHaveTextContent("Success rate: 50.0%");
    expect(summary).toHaveTextContent("Processing time: 840 ms");
    expect(screen.getByTestId("upload-stage")).toHaveTextContent("✓ Uploading");
    expect(screen.getByTestId("upload-stage")).not.toHaveTextContent("%");
    expect(screen.getByText("INVALID_TYPE")).toBeInTheDocument();
    expect(screen.getByText("INVALID_CATEGORY")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Download error report" }));
    expect(downloadFile).toHaveBeenCalledWith("/bulk-uploads/4/error-report.csv", "bulk_4_error_report.csv", undefined);
  });
});

describe("model integrity", () => {
  it("still shows integrity failure and version history when the model is unavailable", async () => {
    routes["/model/metrics"] = { metrics: {} };
    routes["/model/integrity"] = { status: "MISMATCH", message: "Artifact checksum does NOT match EXPECTED_MODEL_SHA256. The model was not loaded.",
      artifact_available: true, model_loaded: false, model_error: "checksum mismatch", expected_checksum: "ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b",
      actual_checksum: "1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef", verified_at: "2026-11-18T07:00:00Z" };
    routes["/model/versions"] = { active_version_id: null, versions: [{ id: 1, model_name: "Random Forest + SMOTENC", model_version: "1.0.0",
      artifact_filename: "credit_default_best_model_final.pkl", artifact_checksum: "ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b",
      sklearn_version: "1.8.0", threshold: 0.5, registered_at: "2026-11-18T06:00:00Z", last_verified_at: "2026-11-18T07:00:00Z",
      last_verification_status: "MISMATCH", active: false, predictions_made: 41 }] };
    // /model/info is not in routes -> rejected like a 503
    renderAt("/model-insights");
    expect(await screen.findByTestId("integrity")).toHaveTextContent("MISMATCH");
    expect(screen.getByTestId("integrity")).toHaveTextContent("No (checksum mismatch)");
    expect(screen.getByText("Model version history")).toBeInTheDocument();
    expect(screen.getByText("41")).toBeInTheDocument();
    expect(screen.queryByText("Active")).not.toBeInTheDocument();
  });
});

const ADMIN = { ...USER, id: 9, email: "root@x.dev", full_name: "Root", role: "ADMIN" };
const LOG = (id, type, created_at, extra = {}) => ({ id, activity_type: type, reference_id: "R-1", entity_type: "prediction", status: "SUCCESS",
  metadata: { prediction_id: 3 }, created_at, user_id: 1, actor: "u@x.dev", ...extra });

describe("roles", () => {
  it("hides Administration from regular users and redirects them away from it", async () => {
    renderAt("/administration");
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Administration" })).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalledWith("/admin/users", expect.anything());
  });

  it("shows admins the Administration page with users and can deactivate an account", async () => {
    routes["/auth/me"] = ADMIN;
    routes["/admin/overview"] = { predictions: { current: { total: 5, default_rate: 0.4, predicted_default: 2, risk: { Low: 2, Medium: 1, High: 2 } }, previous: null },
      trends: [], users: { total: 2, active: 2, admins: 1, with_predictions: 1 }, bulk_uploads: 1, model: { loaded: true, integrity_status: "VERIFIED" } };
    routes["/admin/users"] = [{ ...ADMIN, is_active: true, prediction_count: 0, last_login_at: null },
      { ...USER, is_active: true, prediction_count: 5, last_login_at: "2026-11-18T07:00:00Z" }];
    patch.mockResolvedValueOnce({ data: { id: 1, is_active: false } });
    renderAt("/administration");
    expect(await screen.findByRole("heading", { level: 1, name: "Administration" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Administration" })).toBeInTheDocument();
    expect(await screen.findByText("Registered users")).toBeInTheDocument();
    expect(screen.getByText(/integrity VERIFIED/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Users" }));
    expect(await screen.findByText("You")).toBeInTheDocument(); // cannot act on own account
    await userEvent.click(screen.getByRole("button", { name: "Deactivate" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("/admin/users/1/status", { is_active: false }));
    expect(await screen.findByText("u@x.dev deactivated.")).toBeInTheDocument();
  });
});

describe("audit logs", () => {
  it("filters by status and shows event details", async () => {
    routes["/audit-logs"] = { items: [LOG(5, "CUSTOMER_COMPARED", "2026-11-18T07:00:00Z")], total: 1 };
    render(<MemoryRouter><AuthProvider><AuditLogs /></AuthProvider></MemoryRouter>);
    await userEvent.click(await screen.findByRole("cell", { name: "Customer compared" }));
    expect(screen.getByTestId("audit-detail")).toHaveTextContent('"prediction_id": 3');
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
    await userEvent.selectOptions(screen.getByLabelText("Status"), "FAILURE");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/audit-logs", { params: expect.objectContaining({ status: "FAILURE" }) }));
  });
});

describe("notifications", () => {
  it("keeps the seen-state separate for each account", async () => {
    routes["/audit-logs"] = { items: [LOG(5, "PREDICTION_CREATED", "2026-11-18T07:00:00Z", { metadata: { risk: "High", prediction_id: 3 } })], total: 1 };
    localStorage.setItem("cs_notif_seen_42", "2099-01-01T00:00:00Z"); // another user has seen everything
    renderAt("/");
    const bell = await screen.findByLabelText("Notifications");
    await waitFor(() => expect(within(bell).getByText("1")).toBeInTheDocument()); // still unread for user 1
    await userEvent.click(bell);
    expect(localStorage.getItem("cs_notif_seen_1")).toBe("2026-11-18T07:00:00Z");
    expect(localStorage.getItem("cs_notif_seen_42")).toBe("2099-01-01T00:00:00Z");
  });
});

describe("health panel", () => {
  const comps = (over = {}) => ({ backend_api: { status: "AVAILABLE" }, database: { status: "CONNECTED" }, ml_model: { status: "LOADED" },
    model_artifact: { status: "AVAILABLE" }, artifact_integrity: { status: "VERIFIED" },
    prediction_service: { status: "OPERATIONAL", message: "Test inference on a fixed synthetic customer succeeded.", test_probability: 0.2, latency_ms: 12 }, ...over });
  const row = (name) => screen.getByTestId("health-panel").querySelector(`[data-component="${name}"]`);

  beforeEach(() => {
    routes["/settings"] = { app: { name: "CreditShield AI", version: "1.0.0", about: "x" }, risk_bands: { low_max: 0.3, medium_max: 0.6 },
      threshold: { saved: 0.5, active: 0.5, override: null }, user: USER };
  });

  it("shows each component's own status, including a partial failure", async () => {
    routes["/health"] = { components: comps({ database: { status: "DISCONNECTED", message: "Cannot connect to PostgreSQL." } }) };
    routes["/system/health"] = { active_model_version: "Random Forest + SMOTENC v1.0.0", thresholds: { saved: 0.5, active_for_you: 0.5 },
      your_predictions: { total: 41, last_prediction_at: "2026-11-18T07:00:00Z" }, last_model_verification: "2026-11-18T07:00:00Z",
      last_verification_status: "VERIFIED", migration_revision: "b7c1e2d4a9f0" };
    render(<MemoryRouter><AuthProvider><Settings /></AuthProvider></MemoryRouter>);
    await screen.findByTestId("health-panel");
    expect(row("Backend API")).toHaveTextContent("Available");
    expect(row("PostgreSQL")).toHaveTextContent("Disconnected");
    expect(row("ML model")).toHaveTextContent("Loaded");
    expect(row("Prediction service")).toHaveTextContent("Operational");
    expect(screen.getByText("41 (yours)")).toBeInTheDocument();
    expect(screen.getByText("Not monitored by this application")).toBeInTheDocument();
  });

  it("reports the API as unavailable instead of showing stale OK values", async () => {
    // /health missing from routes -> request rejected
    render(<MemoryRouter><AuthProvider><Settings /></AuthProvider></MemoryRouter>);
    await screen.findByTestId("health-panel");
    expect(row("Backend API")).toHaveTextContent("Unavailable");
    expect(row("PostgreSQL")).toHaveTextContent("Unknown");
    expect(row("Artifact integrity")).toHaveTextContent("Unknown");
  });
});
