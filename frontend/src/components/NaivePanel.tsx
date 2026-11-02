"use client";

import { Fragment, useMemo, type ReactNode } from "react";
import { inlineBold, segmentize, type Segment } from "@/lib/highlight";
import { parseBlocks, type Range } from "@/lib/markdown";
import type { NaiveRun } from "@/lib/reducer";
import { AnswerShell, MetaLine } from "./AnswerShell";

/** Bold runs plus the `<br>` tags models put inside table cells (shown as line breaks, never as HTML). */
function Inline({ text }: { text: string }) {
  const lines = text.split(/<br\s*\/?>/i);
  if (lines.length > 1) {
    return (
      <>
        {lines.map((l, i) => (
          <Fragment key={i}>
            {i > 0 && <br />}
            <Inline text={l} />
          </Fragment>
        ))}
      </>
    );
  }
  return (
    <>
      {inlineBold(text).map((p, i) =>
        p.bold ? (
          <strong key={i} className="font-semibold">
            {p.text}
          </strong>
        ) : (
          <span key={i}>{p.text.replace(/\*\*/g, "")}</span>
        ),
      )}
    </>
  );
}

/** Segments with their absolute offsets, so any [start, end) range of the reply can be rendered with highlights. */
function useOffsets(segments: Segment[]) {
  return useMemo(() => {
    let at = 0;
    return segments.map((s) => {
      const start = at;
      at += s.text.length;
      return { ...s, start, end: at };
    });
  }, [segments]);
}

export function NaivePanel({ run, elapsedMs }: { run: NaiveRun; elapsedMs: number | null }) {
  const claims = useMemo(() => run.analysis?.ungrounded_claims ?? [], [run.analysis]);
  const segments = useMemo(() => segmentize(run.text, claims), [run.text, claims]);
  const located = useOffsets(segments);
  const blocks = useMemo(() => parseBlocks(run.text), [run.text]);
  const running = run.status === "running";
  const streaming = running && run.text.length > 0;

  /** The reply text in `r`, with any flagged claim inside it underlined. */
  const span = (r: Range): ReactNode =>
    located
      .filter((s) => s.end > r.start && s.start < r.end)
      .map((s) => {
        const text = run.text.slice(Math.max(s.start, r.start), Math.min(s.end, r.end));
        return s.reasons.length ? (
          <mark
            key={s.start}
            title={s.reasons.join(" · ")}
            className="cursor-help rounded-sm bg-bad/10 text-inherit underline decoration-bad/70 decoration-wavy underline-offset-4"
          >
            <Inline text={text} />
          </mark>
        ) : (
          <Inline key={s.start} text={text} />
        );
      });

  return (
    <AnswerShell
      label="Naive LLM wrapper"
      tone="naive"
      title="Plain chatbot"
      subtitle="Reads every document at once, then answers"
      run={run}
      footer={
        <>
          <MetaLine run={run} elapsedMs={elapsedMs} />
          {claims.length > 0 && (
            <span className="text-bad">
              {claims.length} {claims.length === 1 ? "claim isn't" : "claims aren't"} backed by the documents
            </span>
          )}
        </>
      }
    >
      <div aria-live="off" className={`scroll-thin max-h-[30rem] space-y-2.5 overflow-y-auto text-[14px] leading-relaxed ${streaming ? "caret" : ""}`}>
        {run.status === "idle" && <span className="text-faint">The plain chatbot&apos;s answer will appear here.</span>}
        {running && !run.text && <span className="text-mute">Reading everything…</span>}
        {blocks.map((b, i) => {
          switch (b.kind) {
            case "heading":
              return (
                <p key={i} className="pt-1 font-semibold">
                  {span(b.range)}
                </p>
              );
            case "item":
              return (
                <div key={i} className="flex gap-2 pl-1">
                  <span aria-hidden className="shrink-0 text-faint">
                    {b.ordered ? b.marker : "•"}
                  </span>
                  <span className="min-w-0">{span(b.range)}</span>
                </div>
              );
            case "rule":
              return <hr key={i} className="border-line" />;
            case "table":
              return (
                <div key={i} className="scroll-thin overflow-x-auto rounded-lg border border-line">
                  <table className="w-full min-w-[28rem] text-left text-[12px] leading-snug">
                    <thead className="bg-raised/70">
                      <tr>
                        {b.header.map((c, j) => (
                          <th key={j} className="px-2.5 py-1.5 font-medium">
                            {span(c)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {b.rows.map((row, r) => (
                        <tr key={r} className="border-t border-line align-top">
                          {row.map((c, j) => (
                            <td key={j} className="px-2.5 py-1.5">
                              {span(c)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              );
            default:
              return (
                <p key={i} className="whitespace-pre-wrap">
                  {span(b.range)}
                </p>
              );
          }
        })}
        {blocks.length === 0 && run.text && <Fragment>{span({ start: 0, end: run.text.length })}</Fragment>}
      </div>
    </AnswerShell>
  );
}
