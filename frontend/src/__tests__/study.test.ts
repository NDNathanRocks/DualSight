import { describe, expect, it } from "vitest";
import { fmtBytes, fmtDue, splitCitations, tokenExpired } from "@/lib/study";

describe("study helpers", () => {
  it("turns citation markers into chips, including grouped and full-width brackets", () => {
    const parts = splitCitations("Glycolysis nets 2 ATP [doc_9a2d9fca3645#0]. Krebs too【doc_9a2d9fca3645#2】 and [doc_9a2d9fca3645#3, doc_9a2d9fca3645#4].");
    expect(parts.filter((p) => "cite" in p).map((p) => ("cite" in p ? p.cite : ""))).toEqual([
      "doc_9a2d9fca3645#0",
      "doc_9a2d9fca3645#2",
      "doc_9a2d9fca3645#3",
      "doc_9a2d9fca3645#4",
    ]);
    expect(parts[0]).toEqual({ text: "Glycolysis nets 2 ATP " });
  });

  it("leaves ordinary brackets alone", () => {
    expect(splitCitations("See [1] and [note]")).toEqual([{ text: "See [1] and [note]" }]);
  });

  it("drops expired or malformed tokens without a round trip", () => {
    const now = Date.UTC(2026, 11, 9);
    expect(tokenExpired(null, now)).toBe(true);
    expect(tokenExpired("garbage", now)).toBe(true);
    expect(tokenExpired(`${now / 1000 - 1}.sig`, now)).toBe(true);
    expect(tokenExpired(`${now / 1000 + 3600}.sig`, now)).toBe(false);
  });

  it("formats sizes and due times", () => {
    expect(fmtBytes(512)).toBe("512 B");
    expect(fmtBytes(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(fmtDue(null)).toBe("no cards scheduled");
    expect(fmtDue(1000, 1000)).toBe("now");
    expect(fmtDue(1000 + 90, 1000)).toBe("in 2 min");
    expect(fmtDue(1000 + 3 * 86400, 1000)).toBe("in 3 days");
  });
});
