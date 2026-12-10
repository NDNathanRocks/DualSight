"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { StudyError, fmtDue, studyApi, type Card, type CardStats } from "@/lib/study";

const GRADES = [
  { grade: "again", label: "Again", hint: "Didn't know it", key: "1", cls: "border-bad/40 text-bad hover:bg-bad/10" },
  { grade: "good", label: "Good", hint: "Got it", key: "2", cls: "border-line hover:bg-raised" },
  { grade: "easy", label: "Easy", hint: "Instantly", key: "3", cls: "border-good/40 text-good hover:bg-good/10" },
] as const;

export function ReviewView({ cid, onDue }: { cid: string; onDue: (n: number) => void }) {
  const [queue, setQueue] = useState<Card[] | null>(null);
  const [stats, setStats] = useState<CardStats | null>(null);
  const [flipped, setFlipped] = useState(false);
  const [done, setDone] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  // Reviews already reflected in `stats` (it is refetched at the end of a session), so the badge never double-counts.
  const counted = useRef(0);
  const doneRef = useRef(0);
  doneRef.current = done;

  const load = useCallback(async () => {
    try {
      const r = await studyApi.cards(cid);
      counted.current = doneRef.current;
      setQueue(r.cards);
      setStats(r.stats);
    } catch (e) {
      setErr(e instanceof StudyError ? e.message : "Couldn't load your cards.");
    }
  }, [cid]);

  useEffect(() => {
    setQueue(null);
    setDone(0);
    doneRef.current = 0; // a new collection starts a new session before the next render catches up
    void load();
  }, [load]);

  const card = queue?.[0];
  useEffect(() => {
    if (stats) onDue(Math.max(0, stats.due - (done - counted.current)));
  }, [stats, done, onDue]);

  const grade = useCallback(
    async (g: "again" | "good" | "easy") => {
      if (!card) return;
      setFlipped(false);
      // "Again" puts the card back at the end of this session, like paper flashcards.
      setQueue((q) => (q ? (g === "again" ? [...q.slice(1), card] : q.slice(1)) : q));
      if (g !== "again") setDone((n) => n + 1);
      try {
        await studyApi.review(card.id, g);
      } catch {
        setErr("That review didn't save; it will come up again.");
      }
      if (queue && queue.length <= 1 && g !== "again") void load();
    },
    [card, queue, load],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!card || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement) return;
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        setFlipped(true);
      } else if (flipped) {
        const g = GRADES.find((x) => x.key === e.key);
        if (g) void grade(g.grade);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card, flipped, grade]);

  const remove = async () => {
    if (!card || !window.confirm("Delete this card?")) return;
    setQueue((q) => (q ? q.slice(1) : q));
    setFlipped(false);
    await studyApi.deleteCard(card.id);
  };

  if (err && !queue) return <p className="py-6 text-[13px] text-bad">{err}</p>;
  if (!queue || !stats) return <p className="py-6 text-[13px] text-mute">Loading…</p>;

  return (
    <div className="space-y-4 py-4">
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-mute">
        <span className="num">{stats.total === 1 ? "1 card" : `${stats.total} cards`}</span>
        <span className="num">{stats.learned} well known</span>
        {done > 0 && <span className="num text-good">{done} reviewed now</span>}
      </div>

      {!card ? (
        <div className="rounded-3xl border border-line bg-panel px-6 py-12 text-center">
          {stats.total === 0 ? (
            <>
              <p className="font-serif text-xl">No flashcards yet</p>
              <p className="mt-2 text-[14px] text-mute">Open Library and choose “Make flashcards” on a document.</p>
            </>
          ) : (
            <>
              <p className="font-serif text-xl">{done > 0 ? `Session done: ${done} reviewed` : "All caught up"}</p>
              <p className="mt-2 text-[14px] text-mute">Next card due {fmtDue(stats.next_due)}.</p>
            </>
          )}
        </div>
      ) : (
        <>
          <button
            type="button"
            onClick={() => setFlipped(true)}
            className="block min-h-[260px] w-full rounded-3xl border border-line bg-panel px-6 py-8 text-left shadow-sm"
            aria-label={flipped ? "Answer shown" : "Show answer"}
          >
            <p className="text-[11px] uppercase tracking-wide text-faint">
              {card.doc_title} · <span className="num">box {card.box}</span>
            </p>
            <p className="mt-4 font-serif text-xl leading-snug">{card.front}</p>
            {flipped ? (
              <p className="rise mt-6 border-t border-line pt-5 text-[16px] leading-relaxed">{card.back}</p>
            ) : (
              <p className="mt-10 text-[13px] text-faint">Tap to show the answer (or press space)</p>
            )}
          </button>
          {flipped && (
            <div className="grid grid-cols-3 gap-2">
              {GRADES.map((g) => (
                <button key={g.grade} type="button" onClick={() => void grade(g.grade)} className={`rounded-2xl border px-2 py-3 text-center ${g.cls}`}>
                  <span className="block text-[15px] font-medium">
                    {g.label}
                    <kbd className="num ml-1.5 hidden rounded border border-current/30 px-1 text-[10px] opacity-60 sm:inline">{g.key}</kbd>
                  </span>
                  <span className="block text-[11px] opacity-70">{g.hint}</span>
                </button>
              ))}
            </div>
          )}
          <div className="flex justify-between text-[12px] text-faint">
            <span className="num">{queue.length} left in this session</span>
            <button type="button" onClick={() => void remove()} className="hover:text-bad">
              Delete card
            </button>
          </div>
          {err && <p className="text-[12px] text-bad">{err}</p>}
        </>
      )}
    </div>
  );
}
