import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const get = vi.fn();
const post = vi.fn();
const patch = vi.fn();
const del = vi.fn();

vi.mock("../services/api", async () => {
  const actual = await vi.importActual("../services/api");
  return {
    ...actual,
    default: {
      get: (...a) => get(...a),
      post: (...a) => post(...a),
      patch: (...a) => patch(...a),
      delete: (...a) => del(...a),
    },
  };
});

import CustomerDisputesSection from "../components/CustomerDisputesSection";
import DisputeTracker, { DisputeStatusBadge } from "../pages/DisputeTracker";
import { NAV_GROUPS } from "../layouts/AppLayout";

const SAMPLE_DISPUTES = [
  {
    id: 1,
    customer_reference: "CUST-101",
    prediction_id: 10,
    disputed_field: "BILL_AMT1",
    original_value: 85000,
    reported_value: 55000,
    dispute_category: "Incorrect Bill Amount",
    description: "Customer disputes Sept bill amount.",
    status: "Received",
    created_at: "2026-11-20T10:00:00Z",
    updated_at: "2026-11-20T10:00:00Z",
  },
  {
    id: 2,
    customer_reference: "CUST-101",
    prediction_id: 10,
    disputed_field: "PAY_0",
    original_value: 2,
    reported_value: -1,
    dispute_category: "Incorrect Repayment Status",
    description: "Payment made on time.",
    status: "Resolved",
    review_notes: "Bank slip verified.",
    verified_value: -1,
    resolved_at: "2026-11-20T12:00:00Z",
    created_at: "2026-11-20T09:00:00Z",
    updated_at: "2026-11-20T12:00:00Z",
  },
];

const SAMPLE_SUMMARY = {
  total: 2,
  received: 1,
  under_review: 0,
  resolved: 1,
  rejected: 0,
};

describe("Credit Data Dispute & Correction Tracker (Frontend)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("registers Dispute Tracker in NAV_GROUPS under Customers", () => {
    const custGroup = NAV_GROUPS.find((g) => g.title === "Customers");
    expect(custGroup).toBeDefined();
    const disputeItem = custGroup.items.find((i) => i.to === "/disputes");
    expect(disputeItem).toBeDefined();
    expect(disputeItem.label).toBe("Dispute Tracker");
  });

  it("renders DisputeStatusBadge with correct label and styling", () => {
    const { rerender } = render(<DisputeStatusBadge status="Received" />);
    expect(screen.getByText("Received")).toBeInTheDocument();

    rerender(<DisputeStatusBadge status="Under Review" />);
    expect(screen.getByText("Under Review")).toBeInTheDocument();

    rerender(<DisputeStatusBadge status="Resolved" />);
    expect(screen.getByText("Resolved")).toBeInTheDocument();

    rerender(<DisputeStatusBadge status="Rejected" />);
    expect(screen.getByText("Rejected")).toBeInTheDocument();
  });

  it("renders DisputeTracker dashboard cards and table", async () => {
    get.mockImplementation((url) => {
      if (url === "/disputes/meta/fields") {
        return Promise.resolve({ data: { supported_fields: ["BILL_AMT1", "PAY_0", "LIMIT_BAL"] } });
      }
      if (url === "/disputes/summary") {
        return Promise.resolve({ data: SAMPLE_SUMMARY });
      }
      if (url === "/disputes") {
        return Promise.resolve({ data: { items: SAMPLE_DISPUTES, total: 2 } });
      }
      return Promise.reject(new Error("Unknown route: " + url));
    });

    render(
      <MemoryRouter>
        <DisputeTracker />
      </MemoryRouter>
    );

    expect(screen.getByText("Credit Data Dispute & Correction Tracker")).toBeInTheDocument();
    expect(screen.getByText("Stakeholder: Customer Credit Data Dispute Officer")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("DSP-0001")).toBeInTheDocument();
      expect(screen.getByText("DSP-0002")).toBeInTheDocument();
    });

    expect(screen.getByRole("button", { name: "Raise Data Dispute" })).toBeInTheDocument();
  });

  it("renders CustomerDisputesSection with summary metrics and history", async () => {
    get.mockImplementation((url) => {
      if (url.includes("/disputes")) {
        return Promise.resolve({
          data: {
            customer_reference: "CUST-101",
            total: 2,
            open: 1,
            resolved: 1,
            rejected: 0,
            disputes: SAMPLE_DISPUTES,
          },
        });
      }
      return Promise.reject(new Error("Unknown route: " + url));
    });

    render(
      <MemoryRouter>
        <CustomerDisputesSection
          customerReference="CUST-101"
          predictionId={10}
          originalData={{ BILL_AMT1: 85000, PAY_0: 2 }}
        />
      </MemoryRouter>
    );

    expect(screen.getByText("Customer Data Disputes")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("DSP-0001")).toBeInTheDocument();
      expect(screen.getByText("DSP-0002")).toBeInTheDocument();
      expect(screen.getByText("Open Disputes")).toBeInTheDocument();
      expect(screen.getByText("Previously Resolved")).toBeInTheDocument();
    });
  });
});
