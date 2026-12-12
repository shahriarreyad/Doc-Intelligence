import { describe, expect, it } from "vitest";
import { formatBytes, formatMoney, titleCase } from "./utils";

describe("formatting helpers", () => {
  it("formats money without inventing a currency", () => {
    expect(formatMoney("1234.5", "EUR")).toContain("1,234.50");
    expect(formatMoney(null, "EUR")).toBe("—");
    expect(formatMoney("10", null)).not.toMatch(/\$|USD/);
  });
  it("formats bytes and titles", () => {
    expect(formatBytes(2048)).toMatch(/2(\.0)? KB/);
    expect(titleCase("NEEDS_REVIEW")).toBe("Needs Review");
  });
});
