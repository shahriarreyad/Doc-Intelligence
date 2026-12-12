import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InvoiceEditor } from "./invoice-editor";
import { makeInvoice, renderWithClient } from "@/test/utils";

const correct = vi.fn();
vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof import("@/lib/api")>()), api: { correct: (...a: unknown[]) => correct(...a) } }));
let role = "reviewer";
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ canEdit: role !== "viewer", user: { role } }) }));

describe("InvoiceEditor", () => {
  beforeEach(() => { correct.mockReset(); role = "reviewer"; });

  it("marks values not found in the source document", () => {
    renderWithClient(<InvoiceEditor documentId="d" invoice={makeInvoice()} />);
    expect(screen.getByText("not in source")).toBeInTheDocument();
    expect(screen.getByDisplayValue("INV-1001")).toBeInTheDocument();
  });

  it("sends only changed fields with the reason", async () => {
    correct.mockResolvedValue({ document: {}, invoices: [], comparisons: [], corrections: [] });
    renderWithClient(<InvoiceEditor documentId="doc-1" invoice={makeInvoice()} />);
    const total = screen.getByLabelText(/^total$/i);
    await userEvent.clear(total);
    await userEvent.type(total, "120.00");
    await userEvent.type(screen.getByLabelText(/reason/i), "Typo on scan");
    await userEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(correct).toHaveBeenCalledTimes(1));
    const [docId, body] = correct.mock.calls[0];
    expect(docId).toBe("doc-1");
    expect(body.fields).toEqual({ total: "120.00" });
    expect(body.reason).toBe("Typo on scan");
  });

  it("blocks invalid input client-side", async () => {
    renderWithClient(<InvoiceEditor documentId="d" invoice={makeInvoice()} />);
    const cur = screen.getByLabelText(/^currency$/i);
    await userEvent.clear(cur);
    await userEvent.type(cur, "EURO");
    await userEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(await screen.findByText("3-letter ISO code")).toBeInTheDocument();
    expect(correct).not.toHaveBeenCalled();
  });

  it("is read-only for viewers", () => {
    role = "viewer";
    renderWithClient(<InvoiceEditor documentId="d" invoice={makeInvoice()} />);
    expect(screen.queryByRole("button", { name: /save/i })).toBeNull();
    expect(screen.getByLabelText(/^total$/i)).toBeDisabled();
  });
});

describe("InvoiceEditor field status and evidence selection", () => {
  it("shows measured field statuses and conflicts, and reports the selected field", async () => {
    role = "reviewer";
    const onSelect = vi.fn();
    const inv = makeInvoice({
      quality: {
        ungrounded_fields: [], ambiguous_fields: [], human_verified_fields: [],
        conflicts: { total: { rules: "110.00", llm: "120.00", llm_grounded: true } },
        field_status: {
          invoice_number: { status: "AUTO_ACCEPTED", reasons: ["grounded", "confident", "rules_pass"] },
          total: { status: "CONFLICTED", reasons: ["methods_disagree"] },
          supplier_name: { status: "NEEDS_REVIEW", reasons: ["low_extractor_confidence(0.4)"] },
        },
      },
    });
    renderWithClient(<InvoiceEditor documentId="d" invoice={inv} onSelectField={onSelect} />);
    expect(screen.getByTestId("status-invoice_number")).toHaveTextContent("Accepted");
    expect(screen.getByTestId("status-total")).toHaveTextContent("Conflict");
    expect(screen.getByTestId("status-supplier_name")).toHaveAttribute("title", expect.stringContaining("low extraction confidence"));
    expect(screen.getByText(/Rules read 110.00; LLM read 120.00/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/^total$/i));
    expect(onSelect).toHaveBeenCalledWith("total");
  });
});
