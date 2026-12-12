export const ACCEPTED = [".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"];
export const MAX_MB = 100;

/** Client-side pre-check; the server repeats every check (size, extension, magic bytes). */
export function validateFile(file: File): string | null {
  const ext = "." + (file.name.split(".").pop() || "").toLowerCase();
  if (!ACCEPTED.includes(ext)) return `Unsupported type ${ext}`;
  if (file.size === 0) return "File is empty";
  if (file.size > MAX_MB * 1024 * 1024) return `Larger than ${MAX_MB} MB`;
  return null;
}
