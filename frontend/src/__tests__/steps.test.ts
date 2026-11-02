import { describe, expect, it } from "vitest";
import { initialEngineered, type EngineeredRun } from "@/lib/reducer";
import { engSteps, interestingStep } from "@/lib/steps";
import type { RouterDecision } from "@/lib/types";

const router = (over: Partial<RouterDecision> = {}): RouterDecision => ({
  complexity_score: 0.3,
  tier: "70b",
  model: "openai/gpt-oss-120b",
  card_kind: "faq",
  injection_detected: false,
  injection_patterns: [],
  sanitized_query: "q",
  reason: "",
  ...over,
});

const run = (over: Partial<EngineeredRun> = {}): EngineeredRun => ({ ...initialEngineered(), ...over });

describe("engSteps", () => {
  it("summarises the pipeline as five plain-language steps", () => {
    const steps = engSteps(run());
    expect(steps.map((s) => s.name)).toEqual(["Safety check", "Memory", "Search", "Write", "Fact-check"]);
    expect(steps.every((s) => s.outcome === null && s.status === "idle")).toBe(true);
  });

  it("calls out a removed attack and opens on it", () => {
    const r = run({ router: router({ injection_detected: true, injection_patterns: ["override_instructions"] }) });
    const safety = engSteps(r)[0];
    expect(safety).toMatchObject({ outcome: "Attack removed", notable: true });
    expect(interestingStep(r)).toBe("safety");
  });

  it("a cache hit skips search and writing", () => {
    const r = run({
      cacheHit: true,
      cache: { hit: true, similarity: 0.97, threshold: 0.92, backend: "memory", matched_query: "earlier" },
    });
    const [, memory, search, write, check] = engSteps(r);
    expect(memory).toMatchObject({ outcome: "Answered before", notable: true });
    expect(search?.outcome).toBe("Skipped");
    expect(write?.outcome).toBe("Skipped");
    expect(check?.outcome).toBe("Checked before");
    expect(interestingStep(r)).toBe("memory");
  });

  it("a critic retry that then passes reads as a fixed claim", () => {
    const r = run({
      critic: [
        { passed: false, faithfulness: 0.5, flagged_claims: ["$600"], retry_requested: true },
        { passed: true, faithfulness: 1, flagged_claims: [], retry_requested: false },
      ],
    });
    expect(engSteps(r)[4]).toMatchObject({ outcome: "Fixed a claim", notable: true });
  });

  it("defaults to the search step when nothing stands out", () => {
    expect(interestingStep(run({ router: router() }))).toBe("search");
  });
});
