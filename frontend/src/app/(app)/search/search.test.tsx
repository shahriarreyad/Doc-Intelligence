import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import SearchPage from "./page";
import { renderWithClient } from "@/test/utils";

const search = vi.fn();
vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof import("@/lib/api")>()), api: { search: (q: unknown) => search(q) } }));

describe("Search page", () => {
  it("submits query, mode and filters and shows the hashing-embeddings note", async () => {
    search.mockResolvedValue({
      mode: "semantic", total: 1, semantic: false, model: "hashing-384", note: "Local hashing embeddings: lexical similarity, not true semantic search.",
      results: [{ document_id: "d1", filename: "syn-0003.pdf", score: 0.81234, snippet: "Northwind tax line", page_number: 1, status: "COMPLETED",
        file_type: "pdf", invoice: { id: "i", invoice_number: "INV321231", invoice_date: "2025-03-01", supplier_name: "Northwind", customer_name: null, total: "100.00", currency: "SGD" }, match: ["text"] }],
    });
    renderWithClient(<SearchPage />);
    await userEvent.type(screen.getByLabelText("Search query"), "Northwind");
    await userEvent.selectOptions(screen.getByLabelText("Search mode"), "semantic");
    await userEvent.type(screen.getByLabelText("Currency"), "sgd");
    await userEvent.click(screen.getByRole("button", { name: /search/i }));
    await waitFor(() => expect(search).toHaveBeenCalled());
    expect(search.mock.calls[0][0]).toMatchObject({ q: "Northwind", mode: "semantic", currency: "SGD" });
    expect(await screen.findByText("syn-0003.pdf")).toBeInTheDocument();
    expect(screen.getByText(/not true semantic search/)).toBeInTheDocument();
  });

  it("validates filters before searching", async () => {
    search.mockReset();
    renderWithClient(<SearchPage />);
    await userEvent.type(screen.getByLabelText("Min total"), "abc");
    await userEvent.click(screen.getByRole("button", { name: /search/i }));
    expect(await screen.findByText("Number")).toBeInTheDocument();
    expect(search).not.toHaveBeenCalled();
  });
});
