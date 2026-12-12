import { describe, expect, it } from "vitest";
import { validateFile, MAX_MB } from "./upload";

const file = (name: string, size: number) => {
  const f = new File(["x"], name);
  Object.defineProperty(f, "size", { value: size });
  return f;
};

describe("validateFile", () => {
  it("accepts supported document types", () => {
    for (const n of ["a.pdf", "b.JPG", "c.png", "d.tiff", "e.xlsx", "f.xls", "g.csv"]) expect(validateFile(file(n, 10))).toBeNull();
  });
  it("rejects unsupported extensions", () => {
    expect(validateFile(file("malware.exe", 10))).toMatch(/Unsupported/);
    expect(validateFile(file("noext", 10))).toMatch(/Unsupported/);
  });
  it("rejects empty and oversized files", () => {
    expect(validateFile(file("a.pdf", 0))).toMatch(/empty/);
    expect(validateFile(file("a.pdf", MAX_MB * 1024 * 1024 + 1))).toMatch(/Larger/);
  });
});
