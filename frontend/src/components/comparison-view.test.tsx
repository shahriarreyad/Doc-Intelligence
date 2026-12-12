import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ComparisonSummary, ComparisonTable } from "./comparison-view";
import { makeComparison } from "@/test/utils";

describe("ComparisonTable", () => {
  it("highlights mismatched fields with the monetary difference", () => {
    render(<ComparisonTable comparison={makeComparison()} />);
    const row = screen.getByTestId("cmp-total");
    expect(within(row).getByText("119.00")).toBeInTheDocument();
    expect(within(row).getByText("129.00")).toBeInTheDocument();
    expect(within(row).getByText("10.00")).toBeInTheDocument();
    expect(within(row).getByText("Totals differ by 10.00")).toBeInTheDocument();
    expect(within(screen.getByTestId("cmp-invoice_number")).queryByText(/differ/)).toBeNull();
  });
  it("summarises counts and match strategy", () => {
    render(<ComparisonSummary comparison={makeComparison()} />);
    expect(screen.getByText(/2 matched · 1 mismatched · 0 not comparable/)).toBeInTheDocument();
    expect(screen.getByText(/matched by invoice_number/)).toBeInTheDocument();
  });
});
