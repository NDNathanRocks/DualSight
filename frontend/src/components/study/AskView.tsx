"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ClueChips } from "@/components/AgentPanel";
import { TOOL_LABEL } from "@/lib/agent";
import { StudyError, streamAsk, studyApi, type HistoryItem, type Source, type Style, type StudyAnswer } from "@/lib/study";
import type { AgentClue } from "@/lib/types";
import { AnswerText, PassageSheet } from "./Answer";

interface Live {
  question: string;
  clues: AgentClue[];
  trail: string[];
  answer: StudyAnswer | null;
  error: string | null;
}

const STYLE_LABEL: Record<Style, string> = { concise: "Concise", detailed: "Detailed", simple: "Explain simply" };

function Badge({ a }: { a: StudyAnswer }) {
  if (a.mode === "refused") return <span className="rounded-full bg-warn/15 px-2 py-0.5 text-[11px] text-warn">Not in your documents</span>;
  if (a.mode === "extractive")
    return <span className="rounded-full bg-warn/15 px-2 py-0.5 text-[11px] text-warn">AI busy: showing passages</span>;
  // The answer model, having read the passages, judges completeness better than the search's coverage estimate.
  const partial = a.missing !== undefined ? a.missing.trim() !== "" : a.verdict === "partial";
  if (partial) return <span className="rounded-full bg-warn/15 px-2 py-0.5 text-[11px] text-warn">Partly covered</span>;
  return <span className="rounded-full bg-good/15 px-2 py-0.5 text-[11px] text-good">Backed by your documents</span>;
}

function Turn({ q, a, onCite, onAsk }: { q: string; a: StudyAnswer; onCite: (s: Source) => void; onAsk: (q: string) => void }) {
  const [clues, setClues] = useState(false);
  // Number sources in the order the answer cites them, so the list and the inline chips agree (1, 2, 3...).
  const cited = a.citations.map((id) => a.sources.find((s) => s.chunk_id === id)).filter((s): s is Source => !!s);
  const ordered = [...cited, ...a.sources.filter((s) => !cited.includes(s))];
  const shown = cited.length ? cited : ordered.slice(0, 3);
  return (
    <article className="space-y-3">
      <div className="flex justify-end">
        <p className="max-w-[88%] whitespace-pre-wrap break-words rounded-3xl rounded-br-lg bg-raised px-4 py-2.5 text-[15px]">{q}</p>
      </div>
      <div className="rounded-3xl rounded-tl-lg border border-agent/25 bg-panel px-4 py-4 sm:px-5">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <Badge a={a} />
          {a.injection_removed.length > 0 && (
            <span className="rounded-full bg-raised px-2 py-0.5 text-[11px] text-mute">Ignored an instruction in the question</span>
          )}
        </div>
        <AnswerText text={a.answer} sources={ordered} onCite={onCite} />
        {a.mode === "llm" && a.missing?.trim() && (
          <p className="mt-2 text-[12px] text-warn">Not in your documents: {a.missing.trim()}</p>
        )}
        {a.unsupported.length > 0 && a.mode === "llm" && (
          <p className="mt-2 text-[12px] text-warn">Check these figures yourself: {a.unsupported.join("; ")}</p>
        )}
        {shown.length > 0 && (
          <div className="mt-4 space-y-1.5">
            <p className="text-[11px] uppercase tracking-wide text-faint">{a.mode === "refused" ? "Closest passages" : "Sources"}</p>
            {shown.map((s) => (
              <button
                key={s.chunk_id}
                type="button"
                onClick={() => onCite(s)}
                className="flex w-full items-baseline gap-2 rounded-xl border border-line px-3 py-2 text-left text-[13px] hover:border-agent/40"
              >
                <span className="num shrink-0 text-agent">{ordered.indexOf(s) + 1}</span>
                <span className="min-w-0 flex-1 truncate">
                  {s.doc_title} <span className="text-faint">· {s.section}{s.page ? ` · p.${s.page}` : ""}</span>
                </span>
              </button>
            ))}
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-faint">
          {a.model && <span>{a.model}</span>}
          {a.tokens > 0 && <span className="num">{a.tokens.toLocaleString()} tokens</span>}
          {a.clues.length > 0 && (
            <button type="button" onClick={() => setClues((o) => !o)} className="text-agent hover:underline">
              {clues ? "Hide clues" : `How it searched (${a.clues.length} clue${a.clues.length > 1 ? "s" : ""})`}
            </button>
          )}
        </div>
        {clues && (
          <div className="mt-2">
            <ClueChips clues={a.clues} />
          </div>
        )}
        {a.follow_ups.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {a.follow_ups.map((f) => (
              <button key={f} type="button" onClick={() => onAsk(f)} className="rounded-full border border-line px-3 py-1 text-left text-[12px] text-mute hover:border-agent/40 hover:text-ink">
                {f}
              </button>
            ))}
          </div>
        )}
      </div>
    </article>
  );
}

export function AskView({ cid, hasDocs, onNeedDocs }: { cid: string; hasDocs: boolean; onNeedDocs: () => void }) {
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [live, setLive] = useState<Live | null>(null);
  const [q, setQ] = useState("");
  const [style, setStyle] = useState<Style>("concise");
  const [busy, setBusy] = useState(false);
  const [source, setSource] = useState<Source | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const ctl = useRef<AbortController | null>(null);

  useEffect(() => {
    setLive(null);
    setLoadErr(null);
    studyApi
      .history(cid)
      .then(setHistory)
      .catch((e: unknown) => setLoadErr(e instanceof StudyError ? e.message : "Couldn't load your questions."));
    return () => ctl.current?.abort();
  }, [cid]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [history.length, live?.answer, live?.clues.length]);

  const ask = useCallback(
    async (question: string) => {
      const text = question.trim();
      if (!text || busy) return;
      setBusy(true);
      setQ("");
      const c = new AbortController();
      ctl.current = c;
      const state: Live = { question: text, clues: [], trail: [], answer: null, error: null };
      setLive({ ...state });
      try {
        await streamAsk(
          cid,
          text,
          style,
          (e) => {
            if (e.event === "clues") state.clues = e.data.clues;
            else if (e.event === "sufficiency") state.clues = e.data.clues;
            else if (e.event === "tool_call")
              state.trail = [...state.trail, `Round ${e.data.round}: ${TOOL_LABEL[e.data.tool] ?? e.data.tool}`];
            else if (e.event === "evidence") state.trail = [...state.trail, `Writing from ${e.data.chunks.length} passages`];
            else if (e.event === "status") state.trail = [...state.trail, e.data.detail];
            else if (e.event === "answer") state.answer = e.data;
            else if (e.event === "error") state.error = e.data.message;
            setLive({ ...state });
          },
          c.signal,
        );
        if (state.answer) {
          const done = state.answer;
          setHistory((h) => [...h, { id: `local-${Date.now()}`, question: text, answer: done, created: Date.now() / 1000 }]);
          setLive(null);
        } else if (!state.error) setLive({ ...state, error: "The answer didn't arrive. Try again." });
      } catch (e) {
        if (!c.signal.aborted) setLive({ ...state, error: e instanceof StudyError ? e.message : "Connection lost." });
      } finally {
        setBusy(false);
      }
    },
    [cid, style, busy],
  );

  const clear = async () => {
    if (!window.confirm("Clear the questions in this collection?")) return;
    await studyApi.clearHistory(cid);
    setHistory([]);
  };

  return (
    <div className="flex flex-col">
      <div className="space-y-8 pb-48 pt-4">
        {loadErr && <p className="text-[13px] text-bad">{loadErr}</p>}
        {history.length === 0 && !live && (
          <div className="py-10 text-center">
            <h2 className="font-serif text-2xl">Ask your notes anything</h2>
            <p className="mx-auto mt-2 max-w-md text-[14px] text-mute">
              Answers come only from your own documents, with every claim linked to the passage it came from. If the answer
              isn&apos;t there, it says so.
            </p>
            {!hasDocs && (
              <button type="button" onClick={onNeedDocs} className="mt-4 rounded-full bg-agent px-4 py-2 text-[14px] text-bg">
                Add your first document
              </button>
            )}
          </div>
        )}
        {history.map((h) => (
          <Turn key={h.id} q={h.question} a={h.answer} onCite={setSource} onAsk={(f) => void ask(f)} />
        ))}
        {live && (
          <article className="space-y-3" aria-live="polite">
            <div className="flex justify-end">
              <p className="max-w-[88%] whitespace-pre-wrap rounded-3xl rounded-br-lg bg-raised px-4 py-2.5 text-[15px]">{live.question}</p>
            </div>
            {live.answer ? (
              <Turn q="" a={live.answer} onCite={setSource} onAsk={(f) => void ask(f)} />
            ) : (
              <div className="space-y-3 rounded-3xl rounded-tl-lg border border-agent/25 bg-panel px-4 py-4">
                <ClueChips clues={live.clues} />
                <ul className="space-y-0.5 text-[12px] text-mute">
                  {live.trail.slice(-4).map((t, i) => (
                    <li key={i} className="rise">
                      {t}
                    </li>
                  ))}
                </ul>
                {live.error ? (
                  <p className="text-[13px] text-bad">{live.error}</p>
                ) : (
                  <p className="flex items-center gap-2 text-[13px] text-mute">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-agent" /> Searching your documents…
                  </p>
                )}
              </div>
            )}
          </article>
        )}
        <div ref={endRef} />
      </div>

      <div className="fixed inset-x-0 bottom-0 z-10 bg-gradient-to-t from-bg from-70% to-transparent pb-[max(env(safe-area-inset-bottom),12px)] pt-6">
        <form
          className="mx-auto max-w-3xl px-3 sm:px-6"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(q);
          }}
        >
          <div className="rounded-3xl border border-line bg-panel p-2 shadow-sm focus-within:border-agent/50">
            <textarea
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void ask(q);
                }
              }}
              rows={2}
              maxLength={2000}
              placeholder={hasDocs ? "Ask about your notes…" : "Add a document first, then ask about it…"}
              aria-label="Question"
              className="w-full resize-none bg-transparent px-3 py-2 text-[16px] outline-none placeholder:text-faint"
            />
            <div className="flex items-center gap-2 px-1">
              <div className="flex gap-1" role="radiogroup" aria-label="Answer style">
                {(Object.keys(STYLE_LABEL) as Style[]).map((s) => (
                  <button
                    key={s}
                    type="button"
                    role="radio"
                    aria-checked={style === s}
                    onClick={() => setStyle(s)}
                    className={`rounded-full px-2.5 py-1 text-[12px] ${style === s ? "bg-agent/15 text-agent" : "text-mute hover:bg-raised"}`}
                  >
                    {STYLE_LABEL[s]}
                  </button>
                ))}
              </div>
              <span className="flex-1" />
              {history.length > 0 && !busy && (
                <button type="button" onClick={() => void clear()} className="text-[12px] text-faint hover:text-ink">
                  Clear
                </button>
              )}
              <button
                type="submit"
                disabled={busy || !q.trim()}
                className="grid h-9 w-9 place-items-center rounded-full bg-agent text-bg disabled:opacity-30"
                aria-label="Ask"
              >
                ↑
              </button>
            </div>
          </div>
        </form>
      </div>
      <PassageSheet source={source} onClose={() => setSource(null)} />
    </div>
  );
}
