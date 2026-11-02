"use client";

import type { CitationTarget } from "@/lib/citations";
import type { EngineeredRun } from "@/lib/reducer";
import { engSteps } from "@/lib/steps";
import { AnswerShell, MetaLine } from "./AnswerShell";
import { ResultCard } from "./ResultCard";

/** While the pipeline runs: a small trail of dots and the current step in words. */
function Progress({ run }: { run: EngineeredRun }) {
  const steps = engSteps(run);
  const current = steps.find((s) => s.status === "active") ?? steps.filter((s) => s.status !== "idle").pop();
  return (
    <div className="flex items-center gap-3 text-[13px] text-mute" aria-live="polite">
      <span className="flex gap-1.5" aria-hidden>
        {steps.map((s) => (
          <span
            key={s.id}
            className={`h-1.5 w-5 rounded-full transition-colors duration-300 ${
              s.status === "active" ? "animate-pulse bg-eng" : s.status === "idle" ? "bg-raised" : "bg-eng/60"
            }`}
          />
        ))}
      </span>
      <span>{current ? `${current.doing}…` : "Starting…"}</span>
    </div>
  );
}

export function EngineeredPanel({
  run,
  elapsedMs,
  onCite,
}: {
  run: EngineeredRun;
  elapsedMs: number | null;
  onCite?: (c: CitationTarget) => void;
}) {
  const running = run.status === "running";
  return (
    <AnswerShell
      label="Nathan's Engineered AI"
      tone="eng"
      title="DualSight"
      subtitle="Finds the right passages, then fact-checks its answer"
      run={run}
      footer={
        <>
          <MetaLine run={run} elapsedMs={elapsedMs} />
          {run.cacheHit && <span className="text-good">Reused a checked answer</span>}
          {run.hallucinationPrevented && run.status === "done" && <span className="text-good">Caught and fixed a wrong claim</span>}
          {run.router?.injection_detected && <span className="text-good">Ignored a hidden instruction</span>}
        </>
      }
    >
      {run.card ? (
        <div className="rise">
          <ResultCard card={run.card} chunks={run.chunks.length ? run.chunks : run.sources} onCite={onCite} />
        </div>
      ) : running ? (
        <Progress run={run} />
      ) : run.status === "idle" ? (
        <span className="text-[14px] text-faint">DualSight&apos;s answer will appear here.</span>
      ) : (
        <span className="text-[13px] text-mute">No answer card was produced.</span>
      )}
    </AnswerShell>
  );
}
