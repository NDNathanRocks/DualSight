import { describe, expect, it } from "vitest";
import { parseBlocks, type Range } from "@/lib/markdown";

const at = (text: string, r: Range) => text.slice(r.start, r.end);

describe("parseBlocks", () => {
  it("splits headings, bullets, numbered items and paragraphs, keeping offsets into the raw text", () => {
    const text = "## Total owed\n\n* Delay: **CAD 700**\n2. Bags: CAD 70\n\nSo the total is CAD 770.";
    const blocks = parseBlocks(text);
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "item", "item", "para"]);
    const [h, a, b, p] = blocks;
    if (h?.kind !== "heading" || a?.kind !== "item" || b?.kind !== "item" || p?.kind !== "para") throw new Error("shape");
    expect(at(text, h.range)).toBe("Total owed");
    expect(at(text, a.range)).toBe("Delay: **CAD 700**");
    expect(b).toMatchObject({ ordered: true, marker: "2." });
    expect(at(text, p.range)).toBe("So the total is CAD 770.");
  });

  it("parses a pipe table into header and row cells, skipping the separator row", () => {
    const text = "| Item | Correct |\n|---|---:|\n| Credit | $12,000 |\n| Support | $0 |";
    const [t] = parseBlocks(text);
    if (t?.kind !== "table") throw new Error("expected a table");
    expect(t.header.map((r) => at(text, r))).toEqual(["Item", "Correct"]);
    expect(t.rows.map((row) => row.map((r) => at(text, r)))).toEqual([
      ["Credit", "$12,000"],
      ["Support", "$0"],
    ]);
  });

  it("treats lone pipe lines without a separator as plain text", () => {
    const text = "| not a table |\nstill text";
    expect(parseBlocks(text).map((b) => b.kind)).toEqual(["para"]);
  });

  it("joins wrapped lines into one paragraph", () => {
    const text = "line one\nline two\n\nnext";
    const blocks = parseBlocks(text);
    expect(blocks).toHaveLength(2);
    const [first] = blocks;
    if (first?.kind !== "para") throw new Error("expected a paragraph");
    expect(at(text, first.range)).toBe("line one\nline two");
  });
});
