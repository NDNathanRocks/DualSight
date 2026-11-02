/**
 * A tiny, offset-preserving markdown block parser for chat replies. Every piece of text keeps its [start, end)
 * range in the original string, so highlights computed on the raw text (ungrounded-claim spans) still land on the
 * right words after rendering. Supports what LLM replies actually use: headings, bullet and numbered lists, pipe
 * tables, and paragraphs. Inline formatting (bold) is handled at render time.
 */

export interface Range {
  start: number;
  end: number;
}

export type Block =
  | { kind: "heading"; level: number; range: Range }
  | { kind: "item"; ordered: boolean; marker: string; range: Range }
  | { kind: "table"; header: Range[]; rows: Range[][] }
  | { kind: "para"; range: Range }
  | { kind: "rule" };

interface Line {
  text: string;
  start: number;
}

function lines(text: string): Line[] {
  const out: Line[] = [];
  let start = 0;
  for (const part of text.split("\n")) {
    out.push({ text: part, start });
    start += part.length + 1;
  }
  return out;
}

/** Trim a range to exclude surrounding whitespace in `text`. */
function trimmed(text: string, start: number, end: number): Range {
  while (start < end && /\s/.test(text[start] ?? "")) start++;
  while (end > start && /\s/.test(text[end - 1] ?? "")) end--;
  return { start, end };
}

const isTableRow = (s: string) => /^\s*\|.*\|\s*$/.test(s);
const isSeparator = (s: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(s);

function cells(text: string, line: Line): Range[] {
  const out: Range[] = [];
  const first = line.text.indexOf("|");
  const last = line.text.lastIndexOf("|");
  let cellStart = first + 1;
  for (let i = first + 1; i <= last; i++) {
    if (line.text[i] === "|") {
      out.push(trimmed(text, line.start + cellStart, line.start + i));
      cellStart = i + 1;
    }
  }
  return out;
}

export function parseBlocks(text: string): Block[] {
  const ls = lines(text);
  const blocks: Block[] = [];
  let para: Range | null = null;
  const flush = () => {
    if (para) blocks.push({ kind: "para", range: trimmed(text, para.start, para.end) });
    para = null;
  };

  const textOf = (i: number) => ls[i]?.text ?? "";
  for (let i = 0; i < ls.length; i++) {
    const line = ls[i];
    if (!line) continue;
    const lineEnd = line.start + line.text.length;
    if (!line.text.trim()) {
      flush();
      continue;
    }
    // Table: a header row followed by a separator row, then any number of body rows.
    if (isTableRow(line.text) && isSeparator(textOf(i + 1))) {
      flush();
      const header = cells(text, line);
      const rows: Range[][] = [];
      let j = i + 2;
      for (let row = ls[j]; row && isTableRow(row.text); row = ls[++j]) rows.push(cells(text, row));
      i = j - 1;
      blocks.push({ kind: "table", header, rows });
      continue;
    }
    const heading = /^\s*(#{1,6})\s+/.exec(line.text);
    if (heading) {
      flush();
      const level = heading[1]?.length ?? 1;
      blocks.push({ kind: "heading", level, range: trimmed(text, line.start + heading[0].length, lineEnd) });
      continue;
    }
    if (/^\s*(?:-\s*){3,}$|^\s*(?:\*\s*){3,}$|^\s*(?:_\s*){3,}$/.test(line.text)) {
      flush();
      blocks.push({ kind: "rule" });
      continue;
    }
    const item = /^\s*([-*•]|\d+[.)])\s+/.exec(line.text);
    if (item) {
      flush();
      const marker = item[1] ?? "•";
      blocks.push({ kind: "item", ordered: /\d/.test(marker), marker, range: trimmed(text, line.start + item[0].length, lineEnd) });
      continue;
    }
    para = para ? { start: para.start, end: lineEnd } : { start: line.start, end: lineEnd };
  }
  flush();
  return blocks;
}
