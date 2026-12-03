import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Mock the HTTP layer only; components, routing and validation run for real.
const get = vi.fn();
const post = vi.fn();
const del = vi.fn();
const downloadFile = vi.fn(() => Promise.resolve());
vi.mock("../services/api", async () => {
  const actual = await vi.importActual("../services/api");
  return {
    ...actual,
    default: { get: (...a) => get(...a), post: (...a) => post(...a), delete: (...a) => del(...a), put: vi.fn() },
    downloadFile: (...a) => downloadFile(...a),
  };
});

import App from "../App";
import { SAMPLE_FORM } from "../utils/fields";

const PRED = {
  id: 7, customer_reference: "CS-TEST-1", default_probability: 0.8348, predicted_class: 1, risk_category: "High",
  threshold_used: 0.5, model_name: "Random Forest + SMOTENC", model_version_label: "1.0.0", model_version_id: 1,
  bulk_upload_id: null, created_at: "2026-11-18T07:00:00Z", original_input_data: { LIMIT_BAL: 80000 },
  engineered_features: { NUM_DELAYED_MONTHS: 2 },
  explanation: { base_value: 0.5, contributions: [{ feature: "PAY_0", value: 0.095 }, { feature: "PAY_6", value: -0.034 }] },
};
const PAGE = { items: [PRED, { ...PRED, id: 8, customer_reference: "CS-TEST-2", predicted_class: 0, risk_category: "Low", default_probability: 0.12 }], total: 2, page: 1, page_size: 20 };

function routeGet(url) {
  const map = {
    "/analytics/summary": { total: 2, predicted_default: 1, predicted_non_default: 1, risk: { Low: 1, Medium: 0, High: 1 }, last_prediction_at: PRED.created_at },
    "/analytics/trends": [{ date: "2026-11-18", total: 2, defaults: 1, non_defaults: 1, avg_probability: 0.47 }],
    "/model/metrics": { metrics: { accuracy: 0.78217 } },
    "/predictions": PAGE,
    "/audit-logs": { items: [], total: 0 },
    "/bulk-uploads": [],
  };
  if (url in map) return Promise.resolve({ data: map[url] });
  return Promise.reject({ response: { status: 404, data: { detail: "Not found" } } });
}

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  get.mockImplementation(routeGet);
});

describe("direct public dashboard entry", () => {
  it("opens the dashboard directly without creating demo sessions or calling auth endpoints", async () => {
    renderAt("/");
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
    expect(get).not.toHaveBeenCalledWith("/auth/me", expect.anything());
    expect(screen.queryByRole("heading", { name: "Sign in" })).not.toBeInTheDocument();
    expect(screen.queryByText(/demo session/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Demo User/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("User menu")).not.toBeInTheDocument();
    expect(screen.queryByText(/Admin sign in/i)).not.toBeInTheDocument();
  });

  it("redirects /login, /register, /admin-login, /audit-logs, /settings, and /administration to the dashboard", async () => {
    for (const p of ["/login", "/register", "/admin-login", "/audit-logs", "/settings", "/administration"]) {
      const { unmount } = renderAt(p);
      expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
      const nav = screen.getByRole("navigation", { name: "Main navigation" });
      expect(nav.querySelector('a[href="/audit-logs"]')).toBeNull();
      expect(nav.querySelector('a[href="/settings"]')).toBeNull();
      expect(nav.querySelector('a[href="/administration"]')).toBeNull();
      unmount();
    }
  });
});

describe("public dashboard workflows", () => {
  it("navigates with the sidebar", async () => {
    renderAt("/");
    await screen.findByRole("heading", { name: "Overview" });
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    await userEvent.click(nav.querySelector('a[href="/customers"]'));
    expect(await screen.findByRole("heading", { level: 1, name: "Customers" })).toBeInTheDocument();
    expect(await screen.findByText("CS-TEST-2")).toBeInTheDocument();
  });

  it("pre-fills all 23 default Risk Assessment inputs and restores them on Reset", async () => {
    renderAt("/risk-assessment");
    await screen.findByRole("heading", { level: 1, name: "Risk Assessment" });
    for (const [k, expected] of Object.entries(SAMPLE_FORM)) {
      expect(document.getElementById(k)).toHaveValue(k === "customer_reference" ? expected : Number.isNaN(Number(expected)) ? expected : document.getElementById(k).tagName === "SELECT" ? expected : Number(expected));
    }
    await userEvent.clear(document.getElementById("LIMIT_BAL"));
    await userEvent.type(document.getElementById("LIMIT_BAL"), "99999");
    expect(document.getElementById("LIMIT_BAL")).toHaveValue(99999);
    await userEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(document.getElementById("LIMIT_BAL")).toHaveValue(200000);
  });

  it("blocks submission when a required risk assessment field is cleared", async () => {
    renderAt("/risk-assessment");
    await screen.findByRole("heading", { level: 1, name: "Risk Assessment" });
    await userEvent.clear(document.getElementById("LIMIT_BAL"));
    await userEvent.click(screen.getByRole("button", { name: "Predict default" }));
    expect(await screen.findByText(/Please correct 1 highlighted field/)).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
  });

  it("submits edited values and renders the prediction result", async () => {
    post.mockResolvedValueOnce({ data: PRED });
    renderAt("/risk-assessment");
    await screen.findByRole("heading", { level: 1, name: "Risk Assessment" });
    const fill = async (id, v) => {
      const el = document.getElementById(id);
      if (el.tagName === "SELECT") {
        await userEvent.selectOptions(el, String(v));
      } else {
        await userEvent.clear(el);
        await userEvent.type(el, String(v));
      }
    };
    const values = { LIMIT_BAL: 80000, AGE: 31, SEX: 2, EDUCATION: 2, MARRIAGE: 1, PAY_0: 2, PAY_2: 2, PAY_3: 0, PAY_4: 0, PAY_5: 0, PAY_6: -1 };
    for (const [k, v] of Object.entries(values)) await fill(k, v);
    for (let i = 1; i <= 6; i++) { await fill(`BILL_AMT${i}`, 1000 * i); await fill(`PAY_AMT${i}`, 100); }
    await userEvent.click(screen.getByRole("button", { name: "Predict default" }));
    expect(await screen.findByTestId("probability")).toHaveTextContent("83.5%");
    expect(screen.getByText("Why this estimate?")).toBeInTheDocument();
    const payload = post.mock.calls[0][1];
    expect(post.mock.calls[0][0]).toBe("/predict");
    expect(payload).toMatchObject({ LIMIT_BAL: 80000, PAY_6: -1, BILL_AMT3: 3000 });
    expect(payload.customer_reference).toBeUndefined();
  });

  it("shows backend errors", async () => {
    post.mockRejectedValueOnce({ response: { status: 503, data: { detail: "Prediction unavailable: Model artifact not found." } } });
    renderAt("/risk-assessment");
    await screen.findByRole("heading", { level: 1, name: "Risk Assessment" });
    await userEvent.click(screen.getByRole("button", { name: "Predict default" }));
    expect(await screen.findByText(/Model artifact not found/)).toBeInTheDocument();
  });

  it("filters customers by risk and exports selected rows", async () => {
    renderAt("/customers");
    await screen.findByText("CS-TEST-1");
    await userEvent.selectOptions(screen.getByLabelText("Risk category"), "High");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/predictions", { params: expect.objectContaining({ risk_category: "High" }) }));
    await userEvent.click(screen.getByLabelText("Select CS-TEST-1"));
    await userEvent.click(screen.getByRole("button", { name: /Export selected \(1\)/ }));
    expect(downloadFile).toHaveBeenCalledWith("/predictions/export", expect.any(String), { ids: "7" });
  });

  it("confirms before deleting a record", async () => {
    del.mockResolvedValueOnce({});
    renderAt("/customers");
    await userEvent.click(await screen.findByLabelText("Delete CS-TEST-1"));
    expect(screen.getByRole("dialog")).toHaveTextContent("CS-TEST-1");
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(del).toHaveBeenCalledWith("/predictions/7"));
    expect(await screen.findByText("Record CS-TEST-1 deleted.")).toBeInTheDocument();
  });

  it("rejects non-CSV files in bulk upload and downloads the template", async () => {
    renderAt("/bulk-prediction");
    const input = await screen.findByTestId("csv-input");
    await userEvent.upload(input, new File(["x"], "data.txt", { type: "text/plain" }), { applyAccept: false });
    expect(await screen.findByText("Please choose a .csv file.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Download CSV template/ }));
    expect(downloadFile).toHaveBeenCalledWith("/predict/bulk/template", expect.any(String));
  });

  it("uploads a CSV and shows bulk results", async () => {
    post.mockResolvedValueOnce({ data: { file_name: "c.csv", readable: true, total_rows: 3, total_columns: 24, columns: ["customer_reference"], preview_rows: [], blank_lines: 0, empty_rows: 0, missing_columns: [], unexpected_columns: [], file_errors: [], valid_rows: 2, invalid_rows: 1, error_summary: [], sample_errors: [], can_proceed: true } });
    post.mockResolvedValueOnce({ data: { id: 3, file_name: "c.csv", total_records: 3, valid_records: 2, invalid_records: 1, default_count: 1,
      non_default_count: 1, processing_status: "completed", created_at: PRED.created_at, risk_distribution: { Low: 1, Medium: 0, High: 1 },
      error_rows: [{ row_number: 4, errors: ["SEX must be one of [1, 2] (got 7)"], data: {} }] } });
    renderAt("/bulk-prediction");
    await userEvent.upload(await screen.findByTestId("csv-input"), new File(["a,b"], "c.csv", { type: "text/csv" }));
    await userEvent.click(await screen.findByRole("button", { name: "Confirm and Run Prediction" }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(await screen.findByText("Results · c.csv", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText(/SEX must be one of/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Download results CSV" }));
    expect(downloadFile).toHaveBeenCalledWith("/predictions/export", expect.any(String), { bulk_upload_id: 3 });
  });

  it("downloads a customer PDF from Reports", async () => {
    renderAt("/reports");
    await screen.findByText("CS-TEST-1");
    await userEvent.click(screen.getAllByRole("button", { name: "PDF" })[0]);
    expect(downloadFile).toHaveBeenCalledWith("/reports/customer/7", "nextpay_CS-TEST-1.pdf");
  });

  it("opens the mobile navigation drawer", async () => {
    renderAt("/");
    await userEvent.click(await screen.findByLabelText("Open menu"));
    expect(screen.getAllByRole("navigation", { name: "Main navigation" })).toHaveLength(2);
    await userEvent.click(screen.getByLabelText("Close menu"));
    expect(screen.getAllByRole("navigation", { name: "Main navigation" })).toHaveLength(1);
  });
});
