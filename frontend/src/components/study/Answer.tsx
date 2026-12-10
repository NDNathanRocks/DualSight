"use client";

import { Fragment, useEffect, useState } from "react";
import { inlineBold } from "@/lib/highlight";
import { parseBlocks } from "@/lib/markdown";
import { splitCitations, studyApi, type Source } from "@/lib/study";

/** Bold/italic text with citation markers turned into numbered chips that open the passage. */
function Inline({ text, sources, onCite }: { text: string; sources: Source[]; onCite: (s: Source) => void }) {
  return (
    <>
      {splitCitations(text).map((part, i) => {
        if ("cite" in part) {
          const n = sources.findIndex((s) => s.chunk_id === part.cite);
          const src = sources[n];
          if (!src) return null;
          return (
            <button
              key={i}
              type="button"
              onClick={() => onCite(src)}
              title={`${src.doc_title} · ${src.section}`}
              className="num mx-0.5 inline-grid h-[18px] min-w-[18px] place-items-center rounded-full bg-agent/15 px-1 align-[1px] text-[11px] text-agent hover:bg-agent/25"
            >
              {n + 1}
            </button>
          );
        }
        return inlineBold(part.text).map((p, j) => {
          const t = p.text.replace(/\*\*/g, "");
          const italic = t.split(/(\*[^*\n]+\*)/g);
          return (
            <Fragment key={`${i}-${j}`}>
              {italic.map((seg, k) =>
                /^\*[^*]+\*$/.test(seg) ? (
                  <em key={k}>{seg.slice(1, -1)}</em>
                ) : p.bold ? (
                  <strong key={k} className="font-semibold">
                    {seg}
                  </strong>
                ) : (
                  <span key={k}>{seg}</span>
                ),
              )}
            </Fragment>
          );
        });
      })}
    </>
  );
}

/** A safe subset of Markdown (React-escaped, never HTML): headings, lists, tables, quotes and paragraphs. */
export function AnswerText({ text, sources, onCite }: { text: string; sources: Source[]; onCite: (s: Source) => void }) {
  const blocks = parseBlocks(text);
  const s = (r: { start: number; end: number }) => text.slice(r.start, r.end);
  return (
    <div className="space-y-2 text-[15px] leading-relaxed">
      {blocks.map((b, i) => {
        switch (b.kind) {
          case "heading":
            return (
              <p key={i} className={`font-semibold ${b.level <= 2 ? "mt-3 text-[16px]" : "mt-2"}`}>
                <Inline text={s(b.range)} sources={sources} onCite={onCite} />
              </p>
            );
          case "item":
            return (
              <div key={i} className="flex gap-2 pl-1">
                <span className="num shrink-0 text-faint">{b.ordered ? b.marker : "•"}</span>
                <span className="min-w-0">
                  <Inline text={s(b.range)} sources={sources} onCite={onCite} />
                </span>
              </div>
            );
          case "table":
            return (
              <div key={i} className="overflow-x-auto">
                <table className="w-full border-collapse text-[13px]">
                  <thead>
                    <tr>
                      {b.header.map((h, j) => (
                        <th key={j} className="border-b border-line px-2 py-1 text-left font-medium">
                          <Inline text={s(h)} sources={sources} onCite={onCite} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {b.rows.map((row, j) => (
                      <tr key={j}>
                        {row.map((c, k) => (
                          <td key={k} className="border-b border-line/60 px-2 py-1 align-top">
                            <Inline text={s(c)} sources={sources} onCite={onCite} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case "rule":
            return <hr key={i} className="border-line" />;
          default: {
            const raw = s(b.range);
            const quote = /^\s*>/.test(raw);
            const body = quote ? raw.replace(/^\s*>\s?/gm, "") : raw;
            return (
              <p key={i} className={quote ? "whitespace-pre-line border-l-2 border-agent/40 pl-3 text-mute" : "whitespace-pre-line"}>
                <Inline text={body} sources={sources} onCite={onCite} />
              </p>
            );
          }
        }
      })}
    </div>
  );
}

/** Bottom sheet with the exact passage, and a button to open the original file at that page. */
export function PassageSheet({ source, onClose }: { source: Source | null; onClose: () => void }) {
  const [opening, setOpening] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    setErr(null);
    if (!source) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [source, onClose]);
  if (!source) return null;
  const body = source.text.split("\n").slice(1).join("\n");
  const openOriginal = async () => {
    setOpening(true);
    setErr(null);
    // Open the tab synchronously (popup blockers), then point it at the blob once it has downloaded.
    const win = window.open("", "_blank");
    try {
      const { url, download } = await studyApi.fileUrl(source.doc_id);
      if (download) {
        // Not safely viewable in a tab (e.g. Word or PowerPoint): save it instead.
        win?.close();
        const a = document.createElement("a");
        a.href = url;
        a.download = source.doc_title;
        a.click();
      } else {
        const target = url + (source.page ? `#page=${source.page}` : "");
        if (win) win.location.href = target;
        else window.location.href = target;
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      win?.close();
      setErr("Couldn't open the original file.");
    } finally {
      setOpening(false);
    }
  };
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-ink/30 sm:items-center" onClick={onClose} role="presentation">
      <section
        role="dialog"
        aria-modal="true"
        aria-label="Source passage"
        onClick={(e) => e.stopPropagation()}
        className="rise max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-t-3xl bg-panel p-5 shadow-xl sm:rounded-3xl"
      >
        <header className="mb-3 flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h2 className="font-medium">{source.doc_title}</h2>
            <p className="text-[12px] text-faint">
              {source.section}
              {source.page ? ` · page ${source.page}` : ""}
            </p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-full px-2 py-1 text-mute hover:bg-raised">
            ✕
          </button>
        </header>
        <p className="whitespace-pre-line rounded-2xl bg-raised/60 p-4 text-[14px] leading-relaxed">{body}</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => void openOriginal()}
            disabled={opening}
            className="rounded-full border border-line px-3.5 py-1.5 text-[13px] hover:border-line-strong disabled:opacity-50"
          >
            {opening ? "Opening…" : source.page ? `Open original at page ${source.page}` : "Open original file"}
          </button>
          {err && <span className="text-[12px] text-bad">{err}</span>}
        </div>
      </section>
    </div>
  );
}
