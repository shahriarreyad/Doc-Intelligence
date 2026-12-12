import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import DashboardPage from "./page";
import { renderWithClient } from "@/test/utils";

const overview = vi.fn();
const documents = vi.fn();
vi.mock("@/lib/api", async (orig) => ({
  ...(await orig<typeof import("@/lib/api")>()),
  api: { overview: () => overview(), documents: () => documents(), validationIssues: () => Promise.resolve({ total: 0, page: 1, page_size: 6, rules: [], items: [] }) },
}));

const base = {
  totals: { documents: 0, completed: 0, needs_review: 0, failed: 0, processing: 0, pages: 0, validation_issues: 0, retried_jobs: 0 },
  success_rate: null, processing_time_ms: { avg: null, p50: null, p95: null, samples: 0 }, by_status: {}, by_file_type: {},
  by_class: {}, validation_status: {}, top_issues: [], comparisons: {}, extraction_methods: {}, daily: [], config: {},
};

describe("Dashboard", () => {
  it("shows an honest empty state with no fabricated numbers", async () => {
    overview.mockResolvedValue(base);
    documents.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 6, pages: 0 });
    renderWithClient(<DashboardPage />);
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
    expect(screen.queryByTestId("stat-success-rate")).toBeNull();
  });

  it("renders live totals from the API", async () => {
    overview.mockResolvedValue({ ...base, totals: { ...base.totals, documents: 42, completed: 30, needs_review: 8, failed: 4 }, success_rate: 0.9048,
      by_status: { COMPLETED: 30, NEEDS_REVIEW: 8, FAILED: 4 }, top_issues: [{ rule_id: "TOTAL_MISMATCH", count: 5 }] });
    documents.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 6, pages: 0 });
    renderWithClient(<DashboardPage />);
    expect(await screen.findByTestId("stat-total-documents")).toHaveTextContent("42");
    expect(screen.getByTestId("stat-success-rate")).toHaveTextContent("90.5%");
    expect(screen.getByRole("link", { name: "Total Mismatch" })).toBeInTheDocument();
  });
});
