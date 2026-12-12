import { describe, expect, it } from "vitest";
import { findWordRun, locateEvidence, normKey, splitHighlight, unionBox } from "./evidence";
import type { PageWord } from "./types";

const w = (t: string, x: number, l = 0): PageWord => ({ t, c: 90, b: [x, 0.1 * l, x + 0.05, 0.1 * l + 0.03], l });

describe("evidence matching", () => {
  const words = [w("Invoice", 0.1), w("No:", 0.16), w("INV-2041", 0.22), w("Total", 0.1, 5), w("1,234.50", 0.3, 5), w("Total:80.91", 0.1, 6)];

  it("normalises punctuation and case", () => {
    expect(normKey("INV-2041")).toBe("inv2041");
    expect(normKey("1 234.50")).toBe("123450");
  });

  it("finds a multi-word run", () => {
    expect(findWordRun(words, "Invoice No: INV-2041").map((x) => x.t)).toEqual(["Invoice", "No:", "INV-2041"]);
  });

  it("matches amounts regardless of separators", () => {
    expect(findWordRun(words, "1234.50").map((x) => x.t)).toEqual(["1,234.50"]);
  });

  it("falls back to a word that contains the value", () => {
    expect(findWordRun(words, "80.91").map((x) => x.t)).toEqual(["Total:80.91"]);
  });

  it("returns nothing rather than guessing", () => {
    expect(findWordRun(words, "999.99")).toEqual([]);
    expect(locateEvidence(words, [null, "nope"])).toEqual([]);
  });

  it("computes the union box", () => {
    const run = findWordRun(words, "Invoice No:");
    expect(unionBox(run)).toEqual([0.1, 0, 0.21000000000000002, 0.03]);
  });

  it("splits text for highlighting", () => {
    expect(splitHighlight("Grand TOTAL 10.00", "total 10.00")).toEqual(["Grand ", "TOTAL 10.00", ""]);
    expect(splitHighlight("abc", "zz")).toBeNull();
  });
});
