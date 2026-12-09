import { describe, expect, it } from "vitest";
import { agentActivity, gridRows, howSure, roundSummaries } from "@/lib/agent";
import { agentReducer, initialAgent, type AgentRun } from "@/lib/reducer";
import type { AgentCandidate, AgentClue, RaceEvent } from "@/lib/types";

const common = { run_id: "r", side: "agent" as const, t_ms: 0 };
const clue = (id: string, status: AgentClue["status"], text = id): AgentClue => ({
  id, text, confidence: "high", status, anchors: [], literals: [], given: [],
});
const cand = (id: string, rank: number, support: Record<string, number>): AgentCandidate => ({
  rank, chunk_id: id, doc_id: id.split("#")[0] ?? id, doc_title: `Doc ${id}`, section: "s", score: 0.5, tools: ["hybrid_search"],
  support: Object.fromEntries(
    Object.entries(support).map(([k, v]) => [k, { score: v, level: v >= 0.6 ? "covered" : v >= 0.35 ? "partial" : "none" }]),
  ),
});
const play = (events: RaceEvent[]): AgentRun =>
  events.reduce((s, event) => agentReducer(s, { type: "event", event }), agentReducer(initialAgent(), { type: "start" }));

const twoRounds: RaceEvent[] = [
  { event: "clues", data: { ...common, clues: [clue("c1", "uncovered"), clue("c2", "uncovered")], source: "rules" } },
  { event: "tool_call", data: { ...common, round: 1, clue_id: "all", tool: "hybrid_search", query: "q", hits: ["a#0"], ms: 3 } },
  { event: "tool_call", data: { ...common, round: 1, clue_id: "c1", tool: "exact_search", query: "q", hits: ["a#0"], ms: 1 } },
  { event: "candidates", data: { ...common, round: 1, candidates: [cand("a#0", 1, { c1: 0.9, c2: 0.1 }), cand("b#0", 2, { c1: 0.4, c2: 0.2 })] } },
  {
    event: "sufficiency",
    data: { ...common, round: 1, verdict: "searching", covered: 1, partial: 0, total: 2, clues: [clue("c1", "covered"), clue("c2", "uncovered")], missing: ["c2"], confidence: 0.5 },
  },
  { event: "tool_call", data: { ...common, round: 2, clue_id: "c2", tool: "meaning_search", query: "q2", hits: ["c#0"], ms: 2 } },
  {
    event: "candidates",
    data: { ...common, round: 2, candidates: [cand("c#0", 1, { c1: 0.1, c2: 0.8 }), cand("a#0", 2, { c1: 0.9, c2: 0.1 }), cand("b#0", 3, { c1: 0.4, c2: 0.2 })] },
  },
  {
    event: "sufficiency",
    data: { ...common, round: 2, verdict: "sufficient", covered: 2, partial: 0, total: 2, clues: [clue("c1", "covered"), clue("c2", "covered")], missing: [], confidence: 1 },
  },
  {
    event: "evidence",
    data: {
      ...common, verdict: "sufficient", backs: {},
      chunks: ["c#0", "a#0"].map((id, i) => ({ chunk_id: id, doc_id: id, doc_title: id, section: "s", text: "t", dense_score: null, bm25_score: null, rrf_score: 0.8, rank: i + 1 })),
    },
  },
];

describe("agent reducer", () => {
  it("tracks clues, rounds and per-round checks", () => {
    const run = play(twoRounds);
    expect(run.clues.map((c) => c.status)).toEqual(["covered", "covered"]);
    expect(run.rounds).toHaveLength(2);
    expect(run.checks.map((c) => c.verdict)).toEqual(["searching", "sufficient"]);
    expect(run.chunks.map((c) => c.chunk_id)).toEqual(["c#0", "a#0"]);
  });

  it("keeps the engineered reducer's behaviour for shared events and records a refusal", () => {
    const done: RaceEvent = {
      event: "done",
      data: { ...common, total_ms: 40, usage: { prompt_tokens: 0, completion_tokens: 0, tier: "70b", cost_usd: 0, source: "estimate" }, cache_hit: false, hallucination_prevented: false, mode: "demo", refused: true },
    };
    const run = play([...twoRounds, done]);
    expect(run.status).toBe("done");
    expect(run.refused).toBe(true);
    expect(run.costUsd).toBe(0);
  });
});

describe("agent view logic", () => {
  it("summarises each round's tools and coverage", () => {
    const [r1, r2] = roundSummaries(play(twoRounds)) as [ReturnType<typeof roundSummaries>[number], ReturnType<typeof roundSummaries>[number]];
    expect(r1.tools).toEqual([{ label: "both lenses", count: 1 }, { label: "exact words", count: 1 }]);
    expect([r1.covered, r1.total, r1.verdict]).toEqual([1, 2, "searching"]);
    expect([r2.covered, r2.verdict]).toEqual([2, "sufficient"]);
  });

  it("only fills the meter as clues are backed", () => {
    const partway = play(twoRounds.slice(0, 5));
    expect(howSure(partway).value).toBe(0.5);
    expect(howSure(play(twoRounds)).value).toBe(1);
    expect(howSure(agentReducer(initialAgent(), { type: "start" })).value).toBe(0);
  });

  it("puts used passages first, tracks movement and explains the runner-up", () => {
    const rows = gridRows(play(twoRounds));
    expect(rows.map((r) => [r.candidate.chunk_id, r.used])).toEqual([["c#0", true], ["a#0", true], ["b#0", false]]);
    expect(rows[0]?.moved).toBeNull(); // new this round
    expect(rows[1]?.moved).toBe(-1); // a#0 slipped from 1st to 2nd
    expect(rows[2]?.whyNot).toMatch(/backs it more strongly/);
  });

  it("describes the current activity", () => {
    expect(agentActivity(play(twoRounds.slice(0, 1)))).toBe("Turned the question into clues");
    expect(agentActivity(play(twoRounds.slice(0, 6)))).toMatch(/^Round 2: searching by meaning/);
  });
});
