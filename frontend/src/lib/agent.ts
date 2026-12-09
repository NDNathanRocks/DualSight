/** Pure view logic for the DualSight Agent reply: search trail, "how sure" meter and the clue-by-evidence grid. */
import type { AgentRun } from "./reducer";
import type { AgentCandidate, AgentClue, AgentTool, SufficiencyData } from "./types";

export const TOOL_LABEL: Record<AgentTool, string> = {
  exact_search: "exact words",
  meaning_search: "meaning",
  hybrid_search: "both lenses",
  table_lookup: "table rows",
};

export interface RoundSummary {
  round: number;
  tools: { label: string; count: number }[];
  covered: number;
  total: number;
  verdict: SufficiencyData["verdict"] | null;
}

/** One line per search round: which tools ran, and how many clues were backed afterwards. */
export function roundSummaries(run: AgentRun): RoundSummary[] {
  const rounds = Array.from(new Set(run.calls.map((c) => c.round))).sort((a, b) => a - b);
  return rounds.map((round) => {
    const counts = new Map<string, number>();
    for (const c of run.calls.filter((x) => x.round === round)) {
      const label = TOOL_LABEL[c.tool] ?? c.tool;
      counts.set(label, (counts.get(label) ?? 0) + 1);
    }
    const check = run.checks.find((c) => c.round === round) ?? null;
    return {
      round,
      tools: Array.from(counts, ([label, count]) => ({ label, count })),
      covered: check?.covered ?? 0,
      total: check?.total ?? run.clues.length,
      verdict: check?.verdict ?? null,
    };
  });
}

export interface HowSure {
  /** 0..1: share of the clues backed by a passage. */
  value: number;
  label: string;
  tone: "good" | "warn" | "bad" | "mute";
}

/** The meter only fills as clues are backed by evidence; it is never the model's own opinion of itself. */
export function howSure(run: AgentRun): HowSure {
  const s = run.sufficiency;
  if (!s) return { value: 0, label: "Looking for evidence…", tone: "mute" };
  const value = s.total ? s.covered / s.total : 0;
  if (s.verdict === "sufficient") return { value: 1, label: "Every clue is backed by a passage", tone: "good" };
  if (s.verdict === "insufficient") return { value: 0, label: "No passage backs this question", tone: "bad" };
  if (s.verdict === "partial")
    return { value, label: `${s.covered} of ${s.total} clues backed: treat it as a best guess`, tone: "warn" };
  return { value, label: `${s.covered} of ${s.total} clues backed so far`, tone: "mute" };
}

export interface GridRow {
  candidate: AgentCandidate;
  used: boolean;
  /** Places moved since the previous round (positive = up); null when the passage is new this round. */
  moved: number | null;
  /** Why the agent left this passage out, for passages it did not use. */
  whyNot: string | null;
}

function backs(c: AgentCandidate, level: "covered" | "partial" = "partial"): string[] {
  return Object.entries(c.support)
    .filter(([, s]) => (level === "covered" ? s.level === "covered" : s.level !== "none"))
    .map(([id]) => id);
}

/** Final-round candidates, the passages used in the answer first, each with its movement and a "why not" reason. */
export function gridRows(run: AgentRun, clues: AgentClue[] = run.clues): GridRow[] {
  const last = run.rounds[run.rounds.length - 1];
  if (!last) return [];
  const prev = run.rounds.length > 1 ? run.rounds[run.rounds.length - 2] : null;
  const usedIds = new Set(run.evidence?.chunks.map((c) => c.chunk_id) ?? []);
  const used = last.candidates.filter((c) => usedIds.has(c.chunk_id));
  const label = (id: string) => `C${clues.findIndex((c) => c.id === id) + 1}`;
  const rows: GridRow[] = [];
  for (const c of [...used, ...last.candidates.filter((x) => !usedIds.has(x.chunk_id))]) {
    const before = prev?.candidates.find((x) => x.chunk_id === c.chunk_id);
    let whyNot: string | null = null;
    if (!usedIds.has(c.chunk_id) && run.evidence) {
      const mine = backs(c);
      if (!mine.length) whyNot = "Shares words with the question but backs none of the clues.";
      else {
        const stronger = used.find((u) => mine.every((id) => (u.support[id]?.score ?? 0) >= (c.support[id]?.score ?? 0)));
        whyNot = stronger
          ? `Backs ${mine.map(label).join(", ")}, but “${stronger.doc_title}” backs ${mine.length > 1 ? "them" : "it"} more strongly.`
          : `Backs ${mine.map(label).join(", ")} only weakly; the answer had enough without it.`;
      }
    }
    rows.push({ candidate: c, used: usedIds.has(c.chunk_id), moved: before ? before.rank - c.rank : prev ? null : 0, whyNot });
  }
  return rows;
}

/** What the agent is doing right now, in words (the latest event wins). */
export function agentActivity(run: AgentRun): string {
  if (run.card) return "Answer ready";
  if (run.nodes.critic.status === "active") return "Checking every figure against the evidence";
  if (run.nodes.generator.status === "active") return "Writing the answer from the evidence only";
  if (run.evidence) return "Evidence chosen";
  const call = run.calls[run.calls.length - 1];
  if (call) {
    const clue = run.clues.find((c) => c.id === call.clue_id);
    return clue
      ? `Round ${call.round}: searching by ${TOOL_LABEL[call.tool]} for “${clue.text}”`
      : `Round ${call.round}: searching the whole question`;
  }
  if (run.clues.length) return "Turned the question into clues";
  return "Reading the question";
}
