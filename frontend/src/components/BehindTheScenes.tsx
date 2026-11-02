"use client";

import { type ReactElement, useEffect, useState } from "react";
import { inputRatio, sentTokens } from "@/lib/compare";
import { fmtMs } from "@/lib/format";
import type { EngineeredRun, NaiveRun } from "@/lib/reducer";
import { engSteps, interestingStep, type StepId } from "@/lib/steps";
import { FactCheckDetail, MemoryDetail, SafetyDetail, SearchDetail, WriteDetail } from "./StepDetails";

const DETAIL: Record<StepId, (p: { run: EngineeredRun }) => ReactElement> = {
  safety: SafetyDetail,
  memory: MemoryDetail,
  search: SearchDetail,
  write: WriteDetail,
  check: FactCheckDetail,
};

/** What each side was given to read: the whole knowledge base vs a handful of passages. */
function Reading({ naive, eng }: { naive: NaiveRun; eng: EngineeredRun }) {
  const a = sentTokens(naive);
  const b = sentTokens(eng);
  if (a === null && b === null) return null;
  const max = Math.max(a ?? 0, b ?? 0, 1);
  const ratio = inputRatio(naive, eng);
  const row = (name: string, n: number | null, what: string, tone: string) => (
    <div>
      <div className="mb-1 flex items-baseline justify-between gap-3 text-[12px]">
        <span>
          <span className="text-ink">{name}</span> <span className="text-mute">{what}</span>
        </span>
        <span className="num text-mute">{n === null ? "-" : `${n.toLocaleString("en-US")} tokens`}</span>
      </div>
      <div className="h-2.5 rounded-full bg-raised">
        <div className={`h-full rounded-full ${tone} transition-[width] duration-500`} style={{ width: `${((n ?? 0) / max) * 100}%` }} />
      </div>
    </div>
  );
  const naiveWhat = naive.contextMode === "none" ? "read nothing but the question" : "read the entire knowledge base";
  const engWhat = eng.cacheHit ? "read nothing: answer reused" : `read ${eng.chunks.length} passages`;
  return (
    <div className="space-y-3">
      {row("Plain chatbot", a, naiveWhat, "bg-naive/70")}
      {row("DualSight", eng.cacheHit ? 0 : b, engWhat, "bg-eng")}
      {ratio !== null && ratio >= 1.2 && !eng.cacheHit && (
        <p className="text-[13px] text-mute">
          DualSight read <span className="font-semibold text-ink">{ratio.toFixed(1)}× less</span> and still had what it needed.
          Less to read means less to pay for, and less room to latch onto the wrong clause.
        </p>
      )}
    </div>
  );
}

export function BehindTheScenes({
  naive,
  eng,
  onShowPrompts,
  onShowDocs,
}: {
  naive: NaiveRun;
  eng: EngineeredRun;
  onShowPrompts: () => void;
  onShowDocs: () => void;
}) {
  const steps = engSteps(eng);
  const [active, setActive] = useState<StepId>(() => interestingStep(eng));
  // A new race picks its own most interesting step.
  useEffect(() => {
    if (eng.status === "done") setActive(interestingStep(eng));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eng.raceId, eng.status]);
  const Detail = DETAIL[active];
  const claims = naive.analysis?.ungrounded_claims ?? [];
  const reasons = Array.from(new Set(claims.map((c) => c.reason)));

  return (
    <section id="behind-the-scenes" aria-label="Behind the scenes" className="rise mt-4 space-y-8 rounded-2xl border border-line bg-panel p-5 sm:p-7">
      <div>
        <h3 className="font-serif text-lg">What each one read</h3>
        <p className="mb-4 text-[13px] text-mute">Same model, same documents. The difference is what gets put in front of it.</p>
        <Reading naive={naive} eng={eng} />
      </div>

      <div>
        <h3 className="font-serif text-lg">How DualSight got there</h3>
        <p className="mb-4 text-[13px] text-mute">Five steps ran before the answer was shown. Tap one to see what it did.</p>
        <ol className="grid grid-cols-5 gap-1.5 sm:gap-2" role="tablist" aria-label="Pipeline steps">
          {steps.map((s, i) => {
            const on = s.id === active;
            const done = s.status === "done" || s.status === "error";
            return (
              <li key={s.id} className="min-w-0">
                <button
                  type="button"
                  role="tab"
                  aria-selected={on}
                  onClick={() => setActive(s.id)}
                  className={`flex h-full w-full flex-col items-start gap-1 rounded-xl border px-2 py-2.5 text-left transition-colors sm:px-3 ${
                    on ? "border-ink/60 bg-raised" : "border-line hover:border-line-strong"
                  }`}
                >
                  <span className="flex w-full items-center gap-1.5">
                    <span
                      className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-[10px] ${
                        s.notable ? "bg-eng text-bg" : done ? "bg-eng/15 text-eng" : s.status === "skipped" ? "bg-raised text-faint" : "bg-raised text-mute"
                      }`}
                    >
                      {i + 1}
                    </span>
                    <span className="hidden truncate text-[11px] text-faint sm:inline">{fmtMs(s.latencyMs)}</span>
                  </span>
                  <span className="w-full break-words text-[11px] font-medium leading-tight sm:truncate sm:text-[13px]">{s.name}</span>
                  <span className={`hidden w-full truncate text-[11px] sm:block ${s.notable ? "text-eng" : "text-mute"}`}>
                    {s.outcome ?? (s.status === "active" ? "running…" : "-")}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
        <div className="mt-4 rounded-xl bg-raised/60 p-4" role="tabpanel">
          <Detail run={eng} />
        </div>
      </div>

      <div>
        <h3 className="font-serif text-lg">And the plain chatbot?</h3>
        <p className="mt-1 text-[13px] text-mute">
          None of the above. One prompt, {naive.contextMode === "none" ? "no documents" : "the whole knowledge base pasted in"}, one
          answer, no checks.
          {naive.analysis && !naive.analysis.schema_valid && " Its reply is free text, so nothing downstream can rely on its shape."}
        </p>
        {reasons.length > 0 && (
          <ul className="mt-2 space-y-1 text-[13px]">
            {reasons.map((r) => (
              <li key={r} className="flex gap-2">
                <span aria-hidden className="text-bad">•</span>
                <span>{r}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="flex flex-wrap gap-x-5 gap-y-2 border-t border-line pt-4 text-[13px]">
        <button type="button" onClick={onShowPrompts} className="text-mute underline underline-offset-4 hover:text-ink">
          See the exact prompts sent
        </button>
        <button type="button" onClick={onShowDocs} className="text-mute underline underline-offset-4 hover:text-ink">
          Browse the source documents
        </button>
      </div>
    </section>
  );
}
