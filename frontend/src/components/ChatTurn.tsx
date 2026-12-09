"use client";

import { forwardRef, useState } from "react";
import type { CitationTarget } from "@/lib/citations";
import type { AgentRun, EngineeredRun, NaiveRun } from "@/lib/reducer";
import { AgentPanel } from "./AgentPanel";
import { DegradedBanner } from "./Banners";
import { BehindTheScenes } from "./BehindTheScenes";
import { EngineeredPanel } from "./EngineeredPanel";
import { NaivePanel } from "./NaivePanel";
import { PayloadDrawer } from "./PayloadDrawer";
import { VerdictBar } from "./VerdictBar";
import { WhyNotChatbot } from "./WhyNotChatbot";

/** The user's question, right-aligned like any chat app. */
export function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[min(42rem,88%)] whitespace-pre-wrap break-words rounded-3xl rounded-br-lg bg-raised px-4 py-2.5 text-[15px] leading-relaxed">
        {text}
      </p>
    </div>
  );
}

/**
 * One exchange in the thread: the question, both replies side by side, a one-line verdict, and an optional look
 * behind the scenes. Earlier turns are rendered with the same component, frozen at their final state.
 */
export const ChatTurn = forwardRef<
  HTMLElement,
  {
    query: string;
    naive: NaiveRun;
    eng: EngineeredRun;
    /** The third contender; absent when it was switched off for this question. */
    agent?: AgentRun | null;
    naiveMs: number | null;
    engMs: number | null;
    agentMs?: number | null;
    /** The live (most recent) turn. */
    current: boolean;
    busy: boolean;
    onCite: (c: CitationTarget) => void;
    onShowDocs: () => void;
    onRerun?: () => void;
  }
>(function ChatTurn({ query, naive, eng, agent, naiveMs, engMs, agentMs, current, busy, onCite, onShowDocs, onRerun }, ref) {
  const [behind, setBehind] = useState(false);
  const [why, setWhy] = useState(false);
  const [prompts, setPrompts] = useState(false);
  const ended = (s: string) => s === "done" || s === "error";
  const finished = ended(naive.status) && ended(eng.status) && (!agent || ended(agent.status));
  const degraded = naive.degraded || eng.degraded || !!agent?.degraded;
  return (
    <article ref={ref} aria-label="Exchange" className="scroll-mt-20 space-y-4">
      <UserBubble text={query} />
      {degraded && current && onRerun && (
        <DegradedBanner reason={naive.degradedReason ?? eng.degradedReason ?? agent?.degradedReason ?? null} busy={busy} onRerun={onRerun} />
      )}
      <div className={`grid gap-x-4 gap-y-6 ${agent ? "lg:grid-cols-3" : "lg:grid-cols-2"}`}>
        <NaivePanel run={naive} elapsedMs={naiveMs} />
        <EngineeredPanel run={eng} elapsedMs={engMs} onCite={onCite} />
        {agent && <AgentPanel run={agent} elapsedMs={agentMs ?? null} onCite={onCite} />}
      </div>
      <VerdictBar naive={naive} eng={eng} />
      {finished && (
        <div className="flex flex-wrap justify-center gap-1">
          <button
            type="button"
            onClick={() => setWhy((o) => !o)}
            aria-expanded={why}
            className="rounded-full px-4 py-2 text-[13px] text-mute transition-colors hover:bg-raised hover:text-ink"
          >
            Why not just a chatbot?
          </button>
          <button
            type="button"
            onClick={() => setBehind((o) => !o)}
            aria-expanded={behind}
            className="rounded-full px-4 py-2 text-[13px] text-mute transition-colors hover:bg-raised hover:text-ink"
          >
            {behind ? "Hide what happened" : "How did DualSight get this answer?"}
            <span aria-hidden className={`ml-1.5 inline-block transition-transform ${behind ? "rotate-180" : ""}`}>
              ↓
            </span>
          </button>
        </div>
      )}
      {finished && why && <WhyNotChatbot />}
      {finished && behind && (
        <BehindTheScenes naive={naive} eng={eng} onShowPrompts={() => setPrompts((o) => !o)} onShowDocs={onShowDocs} />
      )}
      {behind && <PayloadDrawer open={prompts} naive={naive.payloads} engineered={eng.payloads} onClose={() => setPrompts(false)} />}
    </article>
  );
});
