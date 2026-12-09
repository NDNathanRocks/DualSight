import { buildScenario, type Flavor } from "./fixtures/scenarios";
import { STATIC_DOMAINS } from "./domains";
import type { AgentClue, DomainInfo, KbDocument, KbDocumentSummary, RaceEvent, RaceRequest, RetrievedChunk, Side } from "./types";

/** NEXT_PUBLIC_MOCK=1 replaces the network with scripted event streams so every UI state is demonstrable offline. */
export const MOCK = process.env.NEXT_PUBLIC_MOCK === "1";

export const MOCK_FLAVORS: { id: Flavor; label: string }[] = [
  { id: "live", label: "Live (provider tokens)" },
  { id: "demo", label: "Demo (estimated, ~)" },
  { id: "degraded", label: "Degraded race" },
];

let flavor: Flavor = "live";
export const getMockFlavor = () => flavor;
export const setMockFlavor = (f: Flavor) => {
  flavor = f;
};

export async function mockStreamRace(
  side: Side,
  body: RaceRequest,
  onEvent: (e: RaceEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  for (const step of side === "agent" ? agentScenario(body) : buildScenario(side, body, flavor)) {
    await new Promise<void>((resolve) => {
      const id = setTimeout(resolve, step.delay);
      signal?.addEventListener("abort", () => {
        clearTimeout(id);
        resolve();
      });
    });
    if (signal?.aborted) return;
    onEvent(step.event);
  }
}

export const mockDomains = (): DomainInfo[] => STATIC_DOMAINS;

export const mockDocs = (): KbDocumentSummary[] => [
  { id: "mock-1", title: "Mock knowledge base document", category: "mock", words: 120 },
];
export const mockDoc = (id: string): KbDocument => ({
  id,
  title: "Mock knowledge base document",
  category: "mock",
  text: "# Mock document\n\nThis is fixture text shown when NEXT_PUBLIC_MOCK=1.",
});

type Step = ReturnType<typeof buildScenario>[number];

/** The agent's mock stream: the engineered scenario's answer, preceded by a scripted two-round evidence search. */
function agentScenario(req: RaceRequest): Step[] {
  const base = buildScenario("engineered", req, flavor).map((st) => ({
    ...st,
    event: { ...st.event, data: { ...st.event.data, side: "agent", run_id: "mock-agent" } } as RaceEvent,
  }));
  let chunks: RetrievedChunk[] = [];
  for (const { event: e } of base) {
    if (e.event === "node_end" && e.data.node === "retriever" && e.data.status !== "skipped") {
      chunks = (e.data.data as { chunks: RetrievedChunk[] }).chunks;
    }
  }
  const sentences = req.query.split(/(?<=[.?!])\s+/).filter(Boolean).slice(0, 3);
  const parts = sentences.length ? sentences : [req.query];
  const clue = (i: number, status: AgentClue["status"]): AgentClue => ({
    id: `c${i + 1}`, text: (parts[i] ?? "").replace(/[.?!]$/, ""), confidence: "high", status, anchors: [], literals: [], given: [],
  });
  const common = (t: number) => ({ run_id: "mock-agent", side: "agent" as const, t_ms: t });
  const support = (j: number, round: number) =>
    Object.fromEntries(parts.map((_, i) => [`c${i + 1}`, { score: i === j || round > 1 ? 0.8 : 0.2, level: i === j || (round > 1 && i === parts.length - 1) ? "covered" as const : "none" as const }]));
  const candidates = (round: number) =>
    chunks.map((c, j) => ({ rank: j + 1, chunk_id: c.chunk_id, doc_id: c.doc_id, doc_title: c.doc_title, section: c.section, score: 0.6 - j * 0.1, support: support(j, round), tools: ["hybrid_search" as const] }));
  const r1 = parts.map((_, i) => clue(i, i === parts.length - 1 && parts.length > 1 ? "uncovered" : "covered"));
  const r2 = parts.map((_, i) => clue(i, "covered"));
  const check = (round: number, clues: AgentClue[], verdict: "searching" | "sufficient") => ({
    ...common(round * 300), round, verdict, covered: clues.filter((c) => c.status === "covered").length, partial: 0,
    total: clues.length, clues, missing: clues.filter((c) => c.status !== "covered").map((c) => c.text), confidence: 1,
  });
  const agentSteps: Step[] = [
    { delay: 120, event: { event: "clues", data: { ...common(120), clues: parts.map((_, i) => clue(i, "uncovered")), source: "rules" } } },
    { delay: 160, event: { event: "tool_call", data: { ...common(280), round: 1, clue_id: "all", tool: "hybrid_search", query: req.query, hits: chunks.map((c) => c.chunk_id), ms: 6 } } },
    { delay: 200, event: { event: "candidates", data: { ...common(480), round: 1, candidates: candidates(1) } } },
    { delay: 120, event: { event: "sufficiency", data: check(1, r1, parts.length > 1 ? "searching" : "sufficient") } },
    ...(parts.length > 1
      ? ([
          { delay: 260, event: { event: "tool_call", data: { ...common(860), round: 2, clue_id: `c${parts.length}`, tool: "exact_search", query: parts[parts.length - 1], hits: chunks.slice(-1).map((c) => c.chunk_id), ms: 3 } } },
          { delay: 200, event: { event: "candidates", data: { ...common(1060), round: 2, candidates: candidates(2) } } },
          { delay: 120, event: { event: "sufficiency", data: check(2, r2, "sufficient") } },
        ] as Step[])
      : []),
    { delay: 80, event: { event: "evidence", data: { ...common(1300), chunks, backs: {}, verdict: "sufficient" } } },
    { delay: 40, event: { event: "budget", data: { ...common(1340), rounds: parts.length > 1 ? 2 : 1, max_rounds: 3, tool_calls: parts.length > 1 ? 2 : 1, max_tool_calls: 12, search_ms: 9, tokens: 0 } } },
  ];
  const at = base.findIndex((st) => st.event.event === "node_start" && st.event.data.node === "cache");
  const rest = base.slice(at).filter((st) => !(st.event.event.startsWith("node_") && ["cache", "retriever"].includes((st.event.data as { node?: string }).node ?? "")));
  return [...base.slice(0, at), ...agentSteps, ...rest];
}
