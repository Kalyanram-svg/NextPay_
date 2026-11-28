import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ANALYSIS from "./fixtures/analysis.json";

const get = vi.fn();
const post = vi.fn();
const put = vi.fn();
const del = vi.fn();
vi.mock("../services/api", async () => {
  const actual = await vi.importActual("../services/api");
  return { ...actual, default: { get: (...a) => get(...a), post: (...a) => post(...a), put: (...a) => put(...a), patch: vi.fn(), delete: (...a) => del(...a) },
    downloadFile: vi.fn(() => Promise.resolve()) };
});

import App from "../App";
import { AuthProvider } from "../context/AuthContext";
import { THEME_KEY, ThemeProvider } from "../context/ThemeContext";
import { NAV_GROUPS } from "../layouts/AppLayout";
import Login from "../pages/Login";
import { tokenStore } from "../services/api";

const USER = { id: 1, email: "u@x.dev", full_name: "User One", role: "USER", created_at: "2026-11-18T06:00:00Z" };
const INPUT = { LIMIT_BAL: 80000, SEX: 2, EDUCATION: 2, MARRIAGE: 1, AGE: 31, PAY_0: 2, PAY_2: 2, PAY_3: 0, PAY_4: 0, PAY_5: 0, PAY_6: -1,
  BILL_AMT1: 76500, BILL_AMT2: 74100, BILL_AMT3: 70250, BILL_AMT4: 52000, BILL_AMT5: 48900, BILL_AMT6: 10200,
  PAY_AMT1: 0, PAY_AMT2: 3000, PAY_AMT3: 2500, PAY_AMT4: 2000, PAY_AMT5: 1800, PAY_AMT6: 1500 };
const REC = { id: 7, customer_reference: "CUST-A", default_probability: 0.8348, predicted_class: 1, risk_category: "High", threshold_used: 0.5,
  model_name: "Random Forest + SMOTENC", model_version_label: "1.0.0", bulk_upload_id: null, created_at: "2026-11-18T07:00:00Z",
  original_input_data: INPUT, engineered_features: { NUM_DELAYED_MONTHS: 2 }, explanation: { base_value: 0.5, contributions: [{ feature: "PAY_0", value: 0.09 }] } };
const FLAG = ANALYSIS.anomalies[0];
const MONITOR = {
  customers_checked: 2, flagged_customers: 1, counts_by_type: { BILL_INCREASE: 1 },
  types: { BILL_INCREASE: "Unusual bill increase", PAYMENT_DECREASE: "Unusual payment decrease", ZERO_PAYMENT: "Zero payment with positive bill",
    REPEATED_DELAYS: "Repeated payment delays", BILL_FLUCTUATION: "Large bill fluctuation" },
  severities: ["Information", "Needs Review", "Significant Change"],
  flags: [{ ...FLAG, customer_reference: "CUST-A", prediction_id: 7 }], message: null,
  note: "Flags show unusual values compared with each customer's own records. They are not confirmed fraud.",
};
const EMPTY_MONITOR = { ...MONITOR, flagged_customers: 0, flags: [], message: "No unusual financial behaviour detected in the available records." };
const PORTFOLIO = {
  customers_in_portfolio: 2, filtered_customers: 2, empty: false, period: "x", filters: {},
  notes: ["Each customer is counted once, using their latest stored prediction."],
  insights: ["1 of 2 customers (50%) have recorded three or more delayed-payment months."],
  metrics: { total_customers: 2, with_payment_delays: 1, with_three_plus_delays: 1, high_utilisation: 1, utilisation_eligible: 2,
    average_utilisation_pct: 55.3, average_monthly_bill: 40000, average_monthly_payment: 5000,
    profile_distribution: { "Consistent Payer": 1, "Occasional Late Payer": 0, "Repeated Late Payer": 1, "Insufficient Data": 0 },
    tag_counts: { "High Credit Utilization": 1, "Variable Payment Behaviour": 0 },
    utilisation_distribution: { Low: 1, Moderate: 0, High: 0, "Very high": 1 },
    delay_distribution: [0, 1, 2, 3, 4, 5, 6].map((k) => ({ delayed_months: k, customers: k === 0 || k === 4 ? 1 : 0 })),
    risk_distribution: { Low: 1, Medium: 0, High: 1 } },
  customers: [{ prediction_id: 7, customer_reference: "CUST-A", risk_category: "High", default_probability: 0.83, repayment_profile: "Repeated Late Payer",
    tags: ["High Credit Utilization"], delayed_months: 4, utilisation_pct: 95.6, band: "Very high" }],
  filter_options: { profiles: ["Consistent Payer", "Occasional Late Payer", "Repeated Late Payer", "Insufficient Data", "High Credit Utilization", "Variable Payment Behaviour"],
    bands: ["Low", "Moderate", "High", "Very high", "N/A"], delay_categories: { none: "No delayed months", "1-2": "1-2 delayed months", "3+": "3 or more delayed months" } },
};

let routes;
beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  tokenStore.set("test-demo-token", true);
  localStorage.clear();
  document.documentElement.className = "";
  routes = {
    "/auth/me": USER, "/predictions": { items: [REC], total: 1, page: 1, page_size: 20 }, "/predictions/7": REC,
    "/predictions/7/financial-analysis": ANALYSIS, "/predictions/7/suggestions": { suggestions: [], positive_message: "ok", disclaimer: "d" },
    "/predictions/7/outcome": { prediction_id: 7, actual_outcome: "PENDING", actual_outcome_label: "Pending", recorded: false },
    "/predictions/7/history": { customer_reference: "CUST-A", records: [] },
    "/audit-logs": { items: [], total: 0 }, "/watchlist": { items: [] }, "/financial/anomalies": MONITOR, "/financial/portfolio": PORTFOLIO,
  };
  get.mockImplementation((url) => (url in routes ? Promise.resolve({ data: routes[url] }) : Promise.reject({ response: { status: 404, data: { detail: "Not found" } } })));
});
const renderAt = (path) =>
  render(<MemoryRouter initialEntries={[path]}><ThemeProvider><AuthProvider><App /></AuthProvider></ThemeProvider></MemoryRouter>);
const loggedIn = () => tokenStore.set("tok");

describe("NextPay branding and navigation", () => {
  it("shows the NextPay brand and grouped navigation", async () => {
    loggedIn();
    renderAt("/");
    const nav = await screen.findByRole("navigation", { name: "Main navigation" });
    expect(within(nav).queryByText(/CreditShield/)).toBeNull();
    expect(screen.getAllByText("NextPay").length).toBeGreaterThan(0);
    const headings = [...nav.querySelectorAll("p")].map((p) => p.textContent);
    expect(headings).toEqual(["Dashboard", "Customers", "Financial Analytics", "Data & Reports"]);
    for (const l of ["Portfolio Insights", "Anomaly Monitor", "Watchlist", "Dispute Tracker"]) expect(within(nav).getByRole("link", { name: l })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: "Audit Logs" })).toBeNull();
    expect(within(nav).queryByRole("link", { name: "Settings" })).toBeNull();
    expect(NAV_GROUPS.flatMap((g) => g.items)).toHaveLength(12);
  });

  it("index.html and package metadata use the NextPay name", () => {
    expect(readFileSync("index.html", "utf8")).toContain("<title>NextPay</title>");
    expect(JSON.parse(readFileSync("package.json", "utf8")).name).toBe("nextpay-frontend");
  });
});

describe("theme", () => {
  it("defaults to light, toggles to dark and remembers the choice", async () => {
    loggedIn();
    const { unmount } = renderAt("/");
    const toggle = await screen.findByRole("button", { name: "Switch to dark mode" });
    expect(document.documentElement).not.toHaveClass("dark");
    await userEvent.click(toggle);
    expect(document.documentElement).toHaveClass("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
    expect(screen.getByRole("button", { name: "Switch to light mode" })).toBeInTheDocument();
    unmount();
    expect(document.documentElement).not.toHaveClass("dark"); // removed when the app shell unmounts
    renderAt("/");
    await screen.findByRole("button", { name: "Switch to light mode" });
    expect(document.documentElement).toHaveClass("dark"); // persisted across reloads
  });

  it("sign-in component never gets the dark class and uses only scoped styles", async () => {
    localStorage.setItem(THEME_KEY, "dark");
    render(<MemoryRouter><ThemeProvider><AuthProvider><Login adminOnly /></AuthProvider></ThemeProvider></MemoryRouter>);
    const shell = await screen.findByTestId("auth-shell");
    expect(document.documentElement).not.toHaveClass("dark");
    expect(shell).toHaveClass("np-auth");
    expect(screen.getByLabelText("Email")).toHaveClass("np-auth-input");
    expect(screen.getByRole("button", { name: "Sign in" })).toHaveClass("np-auth-button");
    const css = readFileSync("src/pages/auth.css", "utf8");
    const selectors = css.replace(/\/\*[\s\S]*?\*\//g, "").match(/^[^@{}\n][^{}]*(?=\{)/gm).flatMap((s) => s.split(",")).map((s) => s.trim()).filter((s) => s && !/^(to|from|\d+%)$/.test(s));
    expect(selectors.length).toBeGreaterThan(10);
    for (const s of selectors) expect(s).toMatch(/^\.np-auth/);
  });

  it("disables the sign-in button while loading", async () => {
    let resolve;
    post.mockReturnValueOnce(new Promise((r) => { resolve = r; }));
    routes["/auth/me"] = { ...USER, role: "ADMIN" };
    render(<MemoryRouter><ThemeProvider><AuthProvider><Login adminOnly /></AuthProvider></ThemeProvider></MemoryRouter>);
    await userEvent.type(await screen.findByLabelText("Email"), "u@x.dev");
    await userEvent.type(screen.getByLabelText("Password"), "Secret123!");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    resolve({ data: { access_token: "tok", expires_in: 1800 } });
  });
});

describe("customer financial tabs", () => {
  it("shows financial health, trends, utilisation and behaviour profile", async () => {
    loggedIn();
    renderAt("/customers/7");
    await userEvent.click(await screen.findByRole("tab", { name: "Financial Health" }));
    expect(await screen.findByText("Customer Financial Health")).toBeInTheDocument();
    expect(within(screen.getByRole("tabpanel", { name: "Financial Health" })).getByText("NT$ 80,000")).toBeInTheDocument();
    expect(screen.getByText("Payment delays in 2 of 6 months.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Payment Trends" }));
    const months = within(screen.getByRole("list", { name: "Monthly repayment status" })).getAllByRole("listitem");
    expect(months.map((m) => m.textContent.slice(0, 3))).toEqual(["Apr", "May", "Jun", "Jul", "Aug", "Sep"]);
    expect(screen.getByText(ANALYSIS.trend.observation)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Credit Utilization" }));
    expect(screen.getAllByText("95.6%").length).toBeGreaterThan(0);

    await userEvent.click(screen.getByRole("tab", { name: "Behaviour Profile" }));
    expect(screen.getByText("Occasional Late Payer")).toBeInTheDocument();
    expect(screen.getByText("High Credit Utilization")).toBeInTheDocument();
    expect(screen.getByText(FLAG.explanation)).toBeInTheDocument();
  });

  it("shows N/A for a missing credit limit", async () => {
    routes["/predictions/7/financial-analysis"] = { ...ANALYSIS, utilisation: { ...ANALYSIS.utilisation, utilisation_pct: null, band: null, headroom: null, average_utilisation_pct: null } };
    loggedIn();
    renderAt("/customers/7#utilisation");
    expect(await screen.findByText("Credit Utilization", { selector: "h3, h2, p, span, div" })).toBeInTheDocument();
    expect(screen.getAllByText("N/A").length).toBeGreaterThanOrEqual(3);
  });

  it("bookmarks a customer from the details page", async () => {
    post.mockResolvedValueOnce({ data: { customer_reference: "CUST-A", created: true } });
    loggedIn();
    renderAt("/customers/7");
    await userEvent.click(await screen.findByRole("button", { name: "Add to watchlist" }));
    expect(post).toHaveBeenCalledWith("/watchlist", { customer_reference: "CUST-A" });
    expect(await screen.findByRole("button", { name: "On watchlist" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("watchlist page", () => {
  it("shows the empty state", async () => {
    loggedIn();
    renderAt("/watchlist");
    expect(await screen.findByText("Your watchlist is empty.")).toBeInTheDocument();
    expect(screen.getByText("Bookmark customers to access their profiles quickly whenever you need them.")).toBeInTheDocument();
  });

  it("lists and removes bookmarked customers", async () => {
    routes["/watchlist"] = { items: [{ customer_reference: "CUST-A", watchlisted_at: "2026-11-18T08:00:00Z", latest_prediction_id: 7,
      latest_prediction_at: REC.created_at, default_probability: 0.8348, risk_category: "High", utilisation_pct: 95.62 }] };
    del.mockResolvedValueOnce({});
    loggedIn();
    renderAt("/watchlist");
    expect(await screen.findByText("CUST-A")).toBeInTheDocument();
    expect(screen.getByText("95.6%")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove CUST-A from watchlist" }));
    expect(del).toHaveBeenCalledWith("/watchlist/CUST-A");
    expect(await screen.findByText("Your watchlist is empty.")).toBeInTheDocument();
  });
});

describe("anomaly monitor", () => {
  it("lists flags, filters by type and marks a flag reviewed", async () => {
    put.mockResolvedValueOnce({ data: { prediction_id: 7, anomaly_key: FLAG.key, review_status: "Reviewed" } });
    loggedIn();
    renderAt("/anomaly-monitor");
    expect(await screen.findByText(FLAG.explanation)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Mark as reviewed: Unusual bill increase for CUST-A/ }));
    expect(put).toHaveBeenCalledWith("/financial/anomalies/review", { prediction_id: 7, anomaly_key: FLAG.key, reviewed: true });
    expect(await screen.findByRole("button", { name: /Mark as not reviewed: Unusual bill increase for CUST-A/ })).toHaveTextContent("Reviewed ✓");
    await userEvent.selectOptions(screen.getByLabelText("Anomaly type"), "ZERO_PAYMENT");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/financial/anomalies", { params: { type: "ZERO_PAYMENT" } }));
  });

  it("shows the no-anomaly message", async () => {
    routes["/financial/anomalies"] = EMPTY_MONITOR;
    loggedIn();
    renderAt("/anomaly-monitor");
    expect(await screen.findByText("No unusual financial behaviour detected in the available records.")).toBeInTheDocument();
  });
});

describe("portfolio insights", () => {
  it("shows metrics and insights and sends filters to the API", async () => {
    loggedIn();
    renderAt("/portfolio-insights");
    expect(await screen.findByText(PORTFOLIO.insights[0])).toBeInTheDocument();
    expect(screen.getByText("Showing 2 of 2 customers.")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Payment delays"), "3+");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/financial/portfolio", { params: { delay_category: "3+" } }));
    await userEvent.selectOptions(screen.getByLabelText("Behaviour profile"), "High Credit Utilization");
    await waitFor(() => expect(get).toHaveBeenCalledWith("/financial/portfolio", { params: { delay_category: "3+", profile: "High Credit Utilization" } }));
  });

  it("shows the no-data state for an account without predictions", async () => {
    routes["/financial/portfolio"] = { ...PORTFOLIO, customers_in_portfolio: 0, filtered_customers: 0, empty: true, metrics: null };
    loggedIn();
    renderAt("/portfolio-insights");
    expect(await screen.findByTestId("no-predictions")).toBeInTheDocument();
  });
});
