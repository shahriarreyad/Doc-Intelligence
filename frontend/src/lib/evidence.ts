import type { PageWord } from "@/lib/types";

/** Normalise for matching: lower-case alphanumerics only, so "1,234.50" matches OCR "1,234.50" or "1234.50". */
export function normKey(s: string | null | undefined): string {
  return (s ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

/**
 * Find the run of consecutive words whose concatenated text equals `needle`
 * (ignoring punctuation and spacing). Falls back to a single word that contains
 * the needle (e.g. "Total:80.91"). Returns [] when nothing matches; the caller
 * never guesses a location.
 */
export function findWordRun(words: PageWord[], needle: string | null | undefined, maxSpan = 40): PageWord[] {
  const target = normKey(needle);
  if (target.length < 2 || words.length === 0) return [];
  const keys = words.map((w) => normKey(w.t));
  for (let i = 0; i < words.length; i++) {
    if (!keys[i] || !target.startsWith(keys[i])) continue;
    let acc = "";
    for (let j = i; j < Math.min(words.length, i + maxSpan); j++) {
      if (!keys[j]) continue;
      const next = acc + keys[j];
      if (!target.startsWith(next)) break;
      acc = next;
      if (acc === target) return words.slice(i, j + 1);
    }
  }
  if (target.length >= 3) {
    const hit = words.find((_, i) => keys[i].includes(target));
    if (hit) return [hit];
  }
  return [];
}

/** Locate a field on a page: try the raw extracted value first, then the evidence line. */
export function locateEvidence(words: PageWord[], candidates: (string | null | undefined)[]): PageWord[] {
  for (const c of candidates) {
    const run = findWordRun(words, c);
    if (run.length) return run;
  }
  return [];
}

/** Union box of a word run, in 0..1 page coordinates. */
export function unionBox(run: PageWord[]): [number, number, number, number] | null {
  if (!run.length) return null;
  return [
    Math.min(...run.map((w) => w.b[0])), Math.min(...run.map((w) => w.b[1])),
    Math.max(...run.map((w) => w.b[2])), Math.max(...run.map((w) => w.b[3])),
  ];
}

/** Split text around the first case-insensitive occurrence of `needle` for <mark> highlighting. */
export function splitHighlight(text: string, needle: string | null | undefined): [string, string, string] | null {
  if (!needle || needle.trim().length < 2) return null;
  const idx = text.toLowerCase().indexOf(needle.trim().toLowerCase());
  if (idx < 0) return null;
  const end = idx + needle.trim().length;
  return [text.slice(0, idx), text.slice(idx, end), text.slice(end)];
}
