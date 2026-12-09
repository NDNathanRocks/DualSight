"use client";

import { useState } from "react";
import { agentActivity, gridRows, howSure, roundSummaries, type GridRow } from "@/lib/agent";
import type { CitationTarget } from "@/lib/citations";
import type { AgentRun } from "@/lib/reducer";
import type { AgentClue, ClueStatus } from "@/lib/types";
import { AnswerShell, MetaLine } from "./AnswerShell";
import { ResultCard } from "./ResultCard";

const CHIP: Record<ClueStatus, string> = {
  covered: "border-good/50 bg-good/10",
  partial: "border-warn/60 bg-warn/10",
  uncovered: "border-line bg-panel text-mute",
  dropped: "border-line bg-panel text-faint line-through",
};
const DOT: Record<ClueStatus, string> = {
  covered: "bg-good",
  partial: "bg-warn",
  uncovered: "bg-line-strong",
  dropped: "bg-line",
};
const STATUS_WORD: Record<ClueStatus, string> = {
  covered: "backed by a passage",
  partial: "partly backed",
  uncovered: "not backed yet",
  dropped: "dropped: nothing matches this remembered detail",
};

/** The question as a checklist: one chip per clue, filling in as evidence is found. Sticky on phones. */
export function ClueChips({ clues }: { clues: AgentClue[] }) {
  if (!clues.length) return null;
  const given = Array.from(new Set(clues.flatMap((c) => c.given)));
  return (
    <div className="sticky top-[5.5rem] z-[5] -mx-5 border-b border-line bg-panel/95 px-5 pb-2.5 pt-1 backdrop-blur sm:top-16 lg:static lg:mx-0 lg:border-0 lg:bg-transparent lg:p-0 lg:backdrop-blur-none">
      <ul className="flex flex-wrap gap-1.5" aria-label="Clues">
        {clues.map((c, i) => (
          <li
            key={c.id}
            title={`${c.text} (${STATUS_WORD[c.status]}${c.confidence === "low" ? "; you sounded unsure" : ""})`}
            className={`flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] transition-colors duration-500 ${CHIP[c.status]} ${
              c.confidence === "low" ? "border-dashed" : ""
            }`}
          >
            <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full transition-colors duration-500 ${DOT[c.status]}`} />
            <span className="num shrink-0 text-faint">C{i + 1}</span>
            <span className="truncate">{c.text}</span>
            <span className="sr-only">: {STATUS_WORD[c.status]}</span>
          </li>
        ))}
      </ul>
      {given.length > 0 && (
        <p className="mt-1.5 text-[11px] text-faint">
          You told it: <span className="num text-mute">{given.join(" · ")}</span> (used as inputs, not searched)
        </p>
      )}
    </div>
  );
}

function SearchTrail({ run }: { run: AgentRun }) {
  const rounds = roundSummaries(run);
  if (!rounds.length) return null;
  return (
    <ol className="space-y-1 text-[12px] text-mute" aria-label="Search rounds">
      {rounds.map((r) => (
        <li key={r.round} className="rise flex flex-wrap items-baseline gap-x-1.5">
          <span className="font-medium text-ink">Round {r.round}</span>
          <span>· {r.tools.map((t) => (t.count > 1 ? `${t.label} ×${t.count}` : t.label)).join(", ")}</span>
          {r.verdict && (
            <span className="num">
              → {r.covered}/{r.total} clues backed
              {r.verdict === "searching" ? ", rewriting the rest" : ""}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}

const SURE_TONE = { good: "bg-good", warn: "bg-warn", bad: "bg-bad", mute: "bg-agent/50" } as const;

function SureMeter({ run }: { run: AgentRun }) {
  const s = howSure(run);
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between gap-3 text-[12px]">
        <span className="text-mute">How sure</span>
        <span className={s.tone === "warn" ? "text-warn" : s.tone === "bad" ? "text-bad" : "text-mute"}>{s.label}</span>
      </div>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-raised"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(s.value * 100)}
        aria-label="Share of clues backed by evidence"
      >
        <div className={`h-full rounded-full transition-[width] duration-700 ${SURE_TONE[s.tone]}`} style={{ width: `${s.value * 100}%` }} />
      </div>
    </div>
  );
}

const CELL = { covered: "bg-good", partial: "bg-warn/70", none: "bg-transparent" } as const;

/** Clues across, passages down: which passage backs which part of the question. Rows open the passage. */
export function ClueGrid({ run, onCite }: { run: AgentRun; onCite?: (c: CitationTarget) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const rows = gridRows(run);
  if (!rows.length || !run.clues.length) return null;
  const textOf = (id: string) => run.evidence?.chunks.find((c) => c.chunk_id === id)?.text ?? "";
  const move = (r: GridRow) =>
    r.moved === null ? "new" : r.moved > 0 ? `↑${r.moved}` : r.moved < 0 ? `↓${-r.moved}` : null;
  return (
    <figure className="space-y-2">
      <figcaption className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-faint">
        <span className="text-[12px] font-medium text-mute">Clues × evidence</span>
        <span className="flex items-center gap-1">
          <span className="h-2.5 w-2.5 rounded-sm bg-good" /> backs it
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2.5 w-2.5 rounded-sm bg-warn/70" /> partly
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2.5 w-2.5 rounded-sm border border-line" /> no
        </span>
      </figcaption>
      <div className="-mx-1 overflow-x-auto px-1">
        <table className="w-full border-separate border-spacing-y-1 text-[12px]">
          <thead>
            <tr>
              <th className="sticky left-0 bg-panel pr-2 text-left font-normal text-faint">Passage</th>
              {run.clues.map((c, i) => (
                <th key={c.id} title={c.text} className="num w-8 px-0.5 text-center font-normal text-faint">
                  C{i + 1}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const c = r.candidate;
              const m = move(r);
              return (
                <tr key={c.chunk_id} className={r.used ? "" : "opacity-70"}>
                  <th scope="row" className="sticky left-0 max-w-[13rem] bg-panel pr-2 text-left font-normal">
                    <button
                      type="button"
                      onClick={() => (r.used ? onCite?.({ docId: c.doc_id, section: c.section, text: textOf(c.chunk_id) }) : setOpen(open === c.chunk_id ? null : c.chunk_id))}
                      className="block w-full truncate text-left hover:underline"
                      title={`${c.doc_title} — ${c.section}${r.used ? "" : " (tap: why wasn't this used?)"}`}
                    >
                      {r.used ? <span className="mr-1 text-good">✓</span> : <span className="mr-1 text-faint">?</span>}
                      {c.doc_title}
                      {m && <span className={`num ml-1 text-[10px] ${m.startsWith("↑") || m === "new" ? "text-agent" : "text-faint"}`}>{m}</span>}
                    </button>
                    {!r.used && open === c.chunk_id && r.whyNot && (
                      <span className="rise mt-0.5 block whitespace-normal text-[11px] text-mute">{r.whyNot}</span>
                    )}
                  </th>
                  {run.clues.map((clue) => {
                    const s = c.support[clue.id];
                    const level = s?.level ?? "none";
                    return (
                      <td key={clue.id} className="px-0.5 text-center align-top">
                        <span
                          className={`mx-auto block h-4 w-6 rounded-sm border transition-colors duration-500 ${
                            level === "none" ? "border-line" : "border-transparent"
                          } ${CELL[level]}`}
                          title={`${clue.text}: ${level === "none" ? "not backed" : level === "partial" ? "partly backed" : "backed"} (${Math.round((s?.score ?? 0) * 100)}%)`}
                        />
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-[11px] text-faint">✓ used in the answer (tap to read it) · ? left out (tap to see why) · ↑↓ moved since the last round</p>
    </figure>
  );
}

function Refusal({ run }: { run: AgentRun }) {
  const missing = run.sufficiency?.missing ?? [];
  return (
    <div className="rise space-y-2 rounded-2xl border border-warn/40 bg-warn/5 p-4">
      <p className="font-medium">Not enough evidence</p>
      <p className="text-[14px] text-mute">
        {run.card?.kind === "faq" ? run.card.answer : "Nothing in these documents backs an answer."} It didn&apos;t ask the
        model to guess, so this reply cost nothing.
      </p>
      {missing.length > 0 && (
        <p className="text-[12px] text-mute">
          Couldn&apos;t back: <span className="text-ink">{missing.join("; ")}</span>
        </p>
      )}
    </div>
  );
}

export function AgentPanel({
  run,
  elapsedMs,
  onCite,
}: {
  run: AgentRun;
  elapsedMs: number | null;
  onCite?: (c: CitationTarget) => void;
}) {
  const [grid, setGrid] = useState(false);
  const running = run.status === "running";
  const partial = run.sufficiency?.verdict === "partial";
  return (
    <AnswerShell
      label="DualSight Agent"
      tone="agent"
      title="DualSight Agent"
      subtitle="Turns your question into clues and searches until each is backed"
      run={run}
      footer={
        <>
          <MetaLine run={run} elapsedMs={elapsedMs} />
          {run.budget && (
            <span className="num" title="Search rounds and tool calls (searching costs no tokens)">
              {run.budget.rounds} {run.budget.rounds === 1 ? "round" : "rounds"} · {run.budget.tool_calls} searches
            </span>
          )}
          {run.refused && <span className="text-good">Declined instead of guessing</span>}
          {run.hallucinationPrevented && run.status === "done" && <span className="text-good">Caught and fixed a wrong claim</span>}
          {run.verdict?.key_applies && (
            <span className={run.verdict.correct ? "text-good" : "text-bad"}>
              {run.verdict.correct ? "Matches the answer key" : "Misses the answer key"}
            </span>
          )}
        </>
      }
    >
      <div className="space-y-3">
        <ClueChips clues={run.clues} />
        {(running || run.rounds.length > 0) && <SearchTrail run={run} />}
        {run.clues.length > 0 && <SureMeter run={run} />}
        {run.refused ? (
          <Refusal run={run} />
        ) : run.card ? (
          <div className="rise space-y-2">
            {partial && (
              <p className="rounded-lg bg-warn/10 px-3 py-2 text-[12px] text-warn">
                Best guess: the documents don&apos;t fully cover {run.sufficiency?.missing.map((m) => `“${m}”`).join(", ")}.
              </p>
            )}
            <ResultCard card={run.card} chunks={run.evidence?.chunks ?? run.chunks} onCite={onCite} />
          </div>
        ) : running ? (
          <p className="flex items-center gap-2 text-[13px] text-mute" aria-live="polite">
            <span aria-hidden className="h-1.5 w-1.5 animate-pulse rounded-full bg-agent" />
            {agentActivity(run)}…
          </p>
        ) : run.status === "idle" ? (
          <span className="text-[14px] text-faint">The agent&apos;s answer will appear here.</span>
        ) : (
          <span className="text-[13px] text-mute">No answer card was produced.</span>
        )}
        {run.rounds.length > 0 && !running && (
          <div>
            <button
              type="button"
              onClick={() => setGrid((g) => !g)}
              aria-expanded={grid}
              className="text-[12px] text-agent underline-offset-4 hover:underline"
            >
              {grid ? "Hide the evidence grid" : "Which passage backs which clue?"}
            </button>
            {grid && (
              <div className="mt-2">
                <ClueGrid run={run} onCite={onCite} />
              </div>
            )}
          </div>
        )}
      </div>
    </AnswerShell>
  );
}
