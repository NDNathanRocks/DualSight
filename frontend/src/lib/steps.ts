import type { EngineeredRun, NodeStatus } from "./reducer";

export type StepId = "safety" | "memory" | "search" | "write" | "check";

export interface Step {
  id: StepId;
  name: string;
  /** What is happening while the step runs. */
  doing: string;
  /** One- or two-word outcome once known, or null. */
  outcome: string | null;
  status: NodeStatus;
  latencyMs: number | null;
  /** The step changed the result in a way worth pointing at (attack removed, cache hit, claim fixed). */
  notable: boolean;
}

function writeStatus(run: EngineeredRun): { status: NodeStatus; latency: number | null } {
  const gen = run.nodes.generator;
  const val = run.nodes.validator;
  const latency = gen.latencyMs === null && val.latencyMs === null ? null : (gen.latencyMs ?? 0) + (val.latencyMs ?? 0);
  if (val.status === "done" || val.status === "error") return { status: val.status, latency };
  if (gen.status === "skipped" || gen.status === "idle") return { status: gen.status, latency };
  return { status: "active", latency };
}

/** The engineered pipeline as five plain-language steps (validator folded into "write"). */
export function engSteps(run: EngineeredRun): Step[] {
  const n = run.nodes;
  const r = run.router;
  const c = run.cache;
  const w = writeStatus(run);
  const last = run.critic[run.critic.length - 1];
  const fixed = run.hallucinationPrevented || run.critic.some((x) => x.retry_requested);
  const faith = run.triad?.faithfulness;
  return [
    {
      id: "safety",
      name: "Safety check",
      doing: "Checking the question",
      outcome: r ? (r.injection_detected ? "Attack removed" : "Clean") : null,
      status: n.router.status,
      latencyMs: n.router.latencyMs,
      notable: !!r?.injection_detected,
    },
    {
      id: "memory",
      name: "Memory",
      doing: "Checking for an earlier answer",
      outcome: c ? (c.hit ? "Answered before" : "New question") : null,
      status: n.cache.status,
      latencyMs: n.cache.latencyMs,
      notable: !!c?.hit,
    },
    {
      id: "search",
      name: "Search",
      doing: "Finding the right passages",
      outcome: run.chunks.length ? `${run.chunks.length} passages` : run.cacheHit ? "Skipped" : null,
      status: n.retriever.status,
      latencyMs: n.retriever.latencyMs,
      notable: false,
    },
    {
      id: "write",
      name: "Write",
      doing: "Writing the answer",
      outcome: run.cacheHit ? "Skipped" : run.validation ? (run.validation.valid ? "Format OK" : "Format failed") : null,
      status: w.status,
      latencyMs: w.latency,
      notable: false,
    },
    {
      id: "check",
      name: "Fact-check",
      doing: "Checking every claim",
      outcome: run.cacheHit
        ? "Checked before"
        : fixed && last?.passed
          ? "Fixed a claim"
          : last
            ? last.passed
              ? faith != null
                ? `${Math.round(faith * 100)}% backed`
                : "Passed"
              : "Flagged"
            : null,
      status: n.critic.status === "idle" && run.triad ? "done" : n.critic.status,
      latencyMs: n.critic.latencyMs,
      notable: fixed,
    },
  ];
}

/** The step a curious user most wants to open first. */
export function interestingStep(run: EngineeredRun): StepId {
  const s = engSteps(run).find((x) => x.notable);
  return s ? s.id : "search";
}
