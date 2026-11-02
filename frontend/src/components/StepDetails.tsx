"use client";

import { useState } from "react";
import { RETRIEVAL_TECH, lensOf } from "@/lib/brand";
import type { EngineeredRun } from "@/lib/reducer";
import { Badge, MeterBar } from "./ui";

const TIER_THRESHOLD = 0.5;

export function SafetyDetail({ run }: { run: EngineeredRun }) {
  const r = run.router;
  if (!r) return <Empty />;
  const pct = r.complexity_score * 100;
  return (
    <div className="space-y-4">
      {r.injection_detected ? (
        <div className="rounded-lg border border-warn/40 bg-warn/5 p-3 text-[13px]">
          <p>
            The question hid instructions meant to hijack the AI ({r.injection_patterns.map((p) => p.replace(/_/g, " ")).join(", ")}).
            They were cut out before anything reached the model. What the model actually saw:
          </p>
          <p className="mt-2 rounded bg-panel px-2.5 py-1.5 font-mono text-[12px]">&ldquo;{r.sanitized_query}&rdquo;</p>
        </div>
      ) : (
        <p className="text-[13px] text-mute">No hidden instructions or override attempts found in the question.</p>
      )}
      <div>
        <div className="mb-1.5 flex justify-between text-[12px]">
          <span className="text-mute">How hard is this question?</span>
          <span className="num">{r.complexity_score.toFixed(2)}</span>
        </div>
        <div className="relative h-2 rounded-full bg-raised">
          <div className="h-full rounded-full bg-eng" style={{ width: `${pct}%` }} />
          <span aria-hidden className="absolute -top-1 h-4 w-px bg-ink/60" style={{ left: `${TIER_THRESHOLD * 100}%` }} />
        </div>
        <div className="mt-1 flex justify-between text-[11px] text-faint">
          <span>easy: small, cheap model</span>
          <span>hard: large model</span>
        </div>
        <p className="mt-2 text-[12px] text-mute" title={r.reason}>
          Sent to the <span className="text-ink">{r.tier === "8b" ? "small, fast model" : "large model"}</span>{" "}
          <span className="font-mono text-[11px] text-faint">({r.model})</span>.
          {r.reason.includes("forces 70b") && " The model setting asked for the large model on both sides."}
        </p>
      </div>
    </div>
  );
}

export function MemoryDetail({ run }: { run: EngineeredRun }) {
  const c = run.cache;
  if (!c) return <Empty />;
  const sim = c.similarity === null ? null : Math.round(c.similarity * 100);
  return (
    <div className="space-y-3 text-[13px]">
      {c.hit ? (
        <p>
          This is the same question as{" "}
          <span className="italic" title={c.matched_query ?? undefined}>
            &ldquo;{shorten(c.matched_query ?? "")}&rdquo;
          </span>{" "}
          ({sim}% similar), so the
          checked answer from last time was reused. No search, no model call, no cost.
        </p>
      ) : c.rejected ? (
        <p>
          It looked like an earlier question ({sim}% similar) but wasn&apos;t reused: {c.rejected}. Answered fresh.
        </p>
      ) : (
        <p className="text-mute">
          {sim === null ? "Nothing in memory yet." : `Closest earlier question was only ${sim}% similar.`} A new answer was
          needed.
        </p>
      )}
      <MeterBar label="Similarity to the closest earlier question" value={c.similarity} />
      <p className="text-[11px] text-faint">Reuse threshold: {Math.round(c.threshold * 100)}%</p>
    </div>
  );
}

const LENS_LABEL = { both: "keyword + meaning", exact: "keyword match", meaning: "meaning match" } as const;

export function SearchDetail({ run }: { run: EngineeredRun }) {
  if (!run.chunks.length) return <Empty text={run.cacheHit ? "Skipped: the answer came from memory." : undefined} />;
  const max = Math.max(...run.chunks.map((c) => c.rrf_score));
  return (
    <div className="space-y-3">
      <p className="text-[13px] text-mute" title={RETRIEVAL_TECH}>
        Two searches ran over the documents, one for exact words and figures, one for meaning. Their results were merged,
        and only these passages were given to the model:
      </p>
      <ol className="space-y-2">
        {run.chunks.map((c) => (
          <li key={c.chunk_id}>
            <details className="group rounded-lg border border-line bg-panel">
              <summary className="flex cursor-pointer list-none items-center gap-3 px-3 py-2 text-[13px]">
                <span className="h-1.5 w-12 shrink-0 rounded-full bg-raised">
                  <span className="block h-full rounded-full bg-eng" style={{ width: `${(c.rrf_score / max) * 100}%` }} />
                </span>
                <span className="min-w-0 flex-1 truncate">
                  {c.doc_title} <span className="text-mute">· {c.section}</span>
                </span>
                <span className="hidden text-[11px] text-faint sm:inline">{LENS_LABEL[lensOf(c.dense_score, c.bm25_score)]}</span>
                <span aria-hidden className="text-faint transition-transform group-open:rotate-90">›</span>
              </summary>
              <p className="whitespace-pre-wrap border-t border-line px-3 py-2 text-[12px] leading-relaxed text-mute">{c.text}</p>
            </details>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function WriteDetail({ run }: { run: EngineeredRun }) {
  const [tab, setTab] = useState<"json" | "raw">("json");
  if (run.cacheHit) return <Empty text="Skipped: the answer came from memory." />;
  const v = run.validation;
  return (
    <div className="space-y-3">
      <p className="text-[13px] text-mute">
        The model had to answer in a fixed format, and every field was checked before the answer was shown.
        {run.nodes.generator.runs > 1 && " The first draft was sent back, so this is the second attempt."}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {v && <Badge tone={v.valid ? "good" : "bad"}>{v.valid ? "Format checks passed" : "Format checks failed"}</Badge>}
        {run.generator && <span className="font-mono text-[11px] text-faint">{run.generator.model}</span>}
      </div>
      <div className="flex gap-4 border-b border-line text-[12px]" role="tablist" aria-label="Model output">
        {(["json", "raw"] as const).map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={`-mb-px min-h-[40px] border-b-2 ${tab === t ? "border-ink text-ink" : "border-transparent text-mute hover:text-ink"}`}
          >
            {t === "json" ? "Checked output" : "Raw model output"}
          </button>
        ))}
      </div>
      <pre className="scroll-thin max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-raised p-3 font-mono text-[11px] leading-relaxed">
        {(tab === "json" ? run.rawJson : run.draft) || "Nothing yet."}
      </pre>
      {v && !v.valid && (
        <ul className="space-y-0.5 text-[12px] text-bad">
          {v.errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function FactCheckDetail({ run }: { run: EngineeredRun }) {
  const t = run.triad;
  return (
    <div className="space-y-4">
      {run.critic.length > 0 ? (
        <ol className="space-y-2">
          {run.critic.map((c, i) => (
            <li key={i} className="text-[13px]">
              <span className={c.passed ? "text-good" : "text-bad"}>
                {run.critic.length > 1 ? `Draft ${i + 1}: ` : ""}
                {c.passed ? "every claim is backed by a passage" : "rejected"}
              </span>
              {c.flagged_claims.length > 0 && (
                <ul className="mt-1 space-y-0.5 pl-3 text-[12px] text-mute">
                  {c.flagged_claims.map((f) => (
                    <li key={f}>“{f}”</li>
                  ))}
                </ul>
              )}
              {c.retry_requested && <p className="mt-1 text-[12px] text-mute">Sent back to be rewritten using only the passages.</p>}
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-[13px] text-mute">{run.cacheHit ? "Checked when the answer was first written." : "Not run yet."}</p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <MeterBar label="Claims backed by sources" value={t?.faithfulness ?? null} />
        <MeterBar label="Needed facts that were found" value={t ? t.context_recall : null} />
        <MeterBar label="Passages on topic" value={t?.context_relevance ?? null} />
        <MeterBar label="Format valid" value={t?.schema_validity ?? null} />
      </div>
    </div>
  );
}

function shorten(s: string, max = 110): string {
  return s.length <= max ? s : `${s.slice(0, s.lastIndexOf(" ", max) > 60 ? s.lastIndexOf(" ", max) : max)}…`;
}

function Empty({ text = "Not run yet." }: { text?: string }) {
  return <p className="text-[13px] text-mute">{text}</p>;
}
