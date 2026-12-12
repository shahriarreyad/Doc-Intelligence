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
