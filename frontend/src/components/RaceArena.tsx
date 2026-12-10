"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { fetchDomains, getSessionId } from "@/lib/api";
import type { CitationFocus, CitationTarget } from "@/lib/citations";
import { B2B_DOMAIN, DEFAULT_DOMAIN, STATIC_DOMAINS, cachePreset, findDomain, heroPreset } from "@/lib/domains";
import { MOCK, MOCK_FLAVORS, getMockFlavor, setMockFlavor } from "@/lib/mock";
import {
  agentReducer,
  engineeredReducer,
  initialAgent,
  initialEngineered,
  initialNaive,
  naiveReducer,
  type AgentRun,
  type EngineeredRun,
  type NaiveRun,
} from "@/lib/reducer";
import { addRace, emptyScoreboard, parseScoreboard, type Scoreboard as Board } from "@/lib/scoreboard";
import { markVisited, newRaceId, readVisited, shouldShowNudge } from "@/lib/session";
import type { ContextMode, Domain, DomainInfo, DomainPreset, ModelMode, PresetId, RaceRequest } from "@/lib/types";
import { TOUR } from "@/lib/brand";
import { useEmbedResize } from "@/lib/useEmbedResize";
import { useTour } from "@/lib/useTour";

// The study library is a separate deployment; link to it only when this build knows where it lives.
const STUDY_LINKED = Boolean(process.env.NEXT_PUBLIC_STUDY_API_URL);
import { useRace, useRunClock } from "@/lib/useRace";
import { B2BNudge } from "./Banners";
import { ChatTurn } from "./ChatTurn";
import { DomainSwitcher } from "./DomainSwitcher";
import { KnowledgeDrawer } from "./KnowledgeDrawer";
import { PromptCards, PromptEditor, StarterCards } from "./PromptCards";
import { RaceConfigBar } from "./RaceConfigBar";
import { Scoreboard } from "./Scoreboard";
import { PitchTour } from "./PitchTour";

const BOARD_KEY = "aegis:scoreboard";
const MAX_HISTORY = 12;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

interface LastRun {
  presetId: PresetId | null;
  variant: "primary" | "paraphrase";
  domain: Domain;
  query: string;
}

/** A finished exchange, frozen so the thread can scroll back through it. */
interface Turn {
  id: number;
  query: string;
  naive: NaiveRun;
  eng: EngineeredRun;
  agent: AgentRun | null;
}

export function RaceArena() {
  const embed = useSearchParams().get("embed") === "true";
  const naive = useRace("naive", naiveReducer, initialNaive);
  const eng = useRace("engineered", engineeredReducer, initialEngineered);
  const agent = useRace("agent", agentReducer, initialAgent);
  const naiveClock = useRunClock(naive.state.status, naive.state.totalMs);
  const engClock = useRunClock(eng.state.status, eng.state.totalMs);
  const agentClock = useRunClock(agent.state.status, agent.state.totalMs);
  /** The third contender is on by default; Options can switch it off (it adds a model call per question). */
  const [agentOn, setAgentOn] = useState(true);
  /** Whether the live turn included the agent (the toggle may change after it was asked). */
  const [agentInTurn, setAgentInTurn] = useState(true);

  const rootRef = useRef<HTMLDivElement>(null);
  const currentRef = useRef<HTMLElement>(null);

  const [domains, setDomains] = useState<DomainInfo[]>(STATIC_DOMAINS);
  const [domainId, setDomainId] = useState<Domain>(DEFAULT_DOMAIN);
  const [contextMode, setContextMode] = useState<ContextMode>("full_kb");
  const [modelMode, setModelMode] = useState<ModelMode>("70b");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<PresetId | null>(null);
  const [board, setBoard] = useState<Board>(emptyScoreboard);
  const [kbOpen, setKbOpen] = useState(false);
  const [kbFocus, setKbFocus] = useState<CitationFocus | null>(null);
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [history, setHistory] = useState<Turn[]>([]);
  /** Whether the live turn belongs to the visible thread (a new chat hides it until the next question). */
  const [showCurrent, setShowCurrent] = useState(false);
  const [lastRun, setLastRun] = useState<LastRun | null>(null);
  const [visited, setVisited] = useState<Domain[]>([]);
  const [nudgeDismissed, setNudgeDismissed] = useState(false);
  const [, setMockTick] = useState(0);
  const sessionId = useRef<string>("");
  const runSeq = useRef(0);
  const scoredSeq = useRef(0);
  const chain = useRef(0); // invalidates an in-flight "cache test" sequence when the user starts something else

  const domain = useMemo(() => findDomain(domains, domainId), [domains, domainId]);

  // Latest values for callbacks that run across awaits (the cache test and the tour start several races in a row).
  const latest = useRef({ naive: naive.state, eng: eng.state, agent: agent.state, agentInTurn, lastRun, showCurrent });
  latest.current = { naive: naive.state, eng: eng.state, agent: agent.state, agentInTurn, lastRun, showCurrent };

  const openCitation = useCallback((c: CitationTarget) => {
    setKbFocus({ ...c, nonce: Date.now() });
    setKbOpen(true);
  }, []);
  const toggleDocs = useCallback(() => {
    setKbFocus(null);
    setKbOpen((o) => !o);
  }, []);

  // --- bootstrap -------------------------------------------------------------------------------
  useEffect(() => {
    sessionId.current = getSessionId();
    try {
      setBoard(parseScoreboard(window.sessionStorage.getItem(BOARD_KEY)));
    } catch {
      /* storage unavailable: start with an empty board */
    }
    setVisited(readVisited());
    const ctl = new AbortController();
    fetchDomains(ctl.signal)
      .then((d) => {
        if (Array.isArray(d) && d.length) setDomains(d);
      })
      .catch(() => {
        /* keep the static fallback */
      });
    return () => ctl.abort();
  }, []);

  useEffect(() => {
    document.documentElement.dataset.embed = embed ? "true" : "false";
  }, [embed]);

  // The active domain counts as visited (sessionStorage, try/catch inside).
  useEffect(() => {
    setVisited((v) => markVisited(domainId, v));
  }, [domainId]);

  // --- scoring ----------------------------------------------------------------------------------
  useEffect(() => {
    if (naive.state.status !== "done" || eng.state.status !== "done") return;
    if (scoredSeq.current === runSeq.current) return;
    scoredSeq.current = runSeq.current;
    setBoard((b) => {
      const next = addRace(b, naive.state, eng.state); // degraded races are excluded inside addRace
      try {
        window.sessionStorage.setItem(BOARD_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  }, [naive.state, eng.state]);

  const resetBoard = useCallback(() => {
    setBoard(emptyScoreboard());
    try {
      window.sessionStorage.removeItem(BOARD_KEY);
    } catch {
      /* ignore */
    }
  }, []);

  // --- asking -----------------------------------------------------------------------------------
  const busy =
    naive.state.status === "running" || eng.state.status === "running" || (agentInTurn && agent.state.status === "running");
  const finished = naive.state.status === "done" && eng.state.status === "done";

  const race = useCallback(
    async (q: string, presetId: PresetId | null, variant: "primary" | "paraphrase") => {
      // The exchange on screen moves up into the thread before the new one starts.
      const prev = latest.current;
      if (prev.showCurrent && prev.lastRun && prev.naive.status !== "idle") {
        const turn: Turn = {
          id: runSeq.current,
          query: prev.lastRun.query,
          naive: prev.naive,
          eng: prev.eng,
          agent: prev.agentInTurn ? prev.agent : null,
        };
        setHistory((h) => [...h, turn].slice(-MAX_HISTORY));
      }
      runSeq.current += 1;
      setLastRun({ presetId, variant, domain: domainId, query: q });
      setShowCurrent(true);
      setQuery("");
      setOptionsOpen(false);
      window.setTimeout(() => currentRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
      const req: RaceRequest = {
        query: q,
        domain: domainId,
        context_mode: contextMode,
        model_mode: modelMode,
        race_id: newRaceId(), // one id for both sides: the server decides provider/mode once per race
        preset_id: presetId,
        variant,
        session_id: sessionId.current,
      };
      setAgentInTurn(agentOn);
      await Promise.allSettled([naive.start(req), eng.start(req), ...(agentOn ? [agent.start(req)] : [])]);
    },
    [naive, eng, agent, agentOn, domainId, contextMode, modelMode],
  );

  /** Unedited preset text keeps its preset id (so the answer key applies); an edited prompt is a custom query. */
  const run = useCallback(() => {
    const q = query.trim();
    if (!q || busy) return;
    const preset = domain.presets.find((p) => p.id === selected && p.query === q);
    chain.current += 1;
    void race(q, preset ? preset.id : null, "primary");
  }, [query, busy, domain, selected, race]);

  const pickPreset = useCallback(
    (p: DomainPreset) => {
      if (busy) return;
      setSelected(p.id);
      chain.current += 1;
      void race(p.query, p.id, "primary");
    },
    [busy, race],
  );

  const newChat = useCallback(() => {
    chain.current += 1;
    setHistory([]);
    setShowCurrent(false);
    setSelected(null);
    setQuery("");
    setKbOpen(false);
    setKbFocus(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  /** A different topic starts a fresh conversation. */
  const switchDomain = useCallback(
    (d: Domain, fillHero = false) => {
      newChat();
      setDomainId(d);
      const hero = fillHero ? heroPreset(findDomain(domains, d)) : undefined;
      if (hero) {
        setSelected(hero.id);
        setQuery(hero.query);
      }
    },
    [domains, newChat],
  );

  const cache = cachePreset(domain);
  const runFollowUp = useCallback(() => {
    if (!cache?.paraphrase) return;
    chain.current += 1;
    void race(cache.paraphrase, cache.id, "paraphrase");
  }, [cache, race]);

  const runCacheTest = useCallback(async () => {
    if (!cache?.paraphrase) return;
    const token = ++chain.current;
    setSelected(cache.id);
    await race(cache.query, cache.id, "primary");
    await sleep(900);
    if (chain.current !== token) return;
    await race(cache.paraphrase, cache.id, "paraphrase");
  }, [cache, race]);

  const rerun = useCallback(() => {
    if (lastRun && !busy) void race(lastRun.query, lastRun.presetId, lastRun.variant);
  }, [lastRun, busy, race]);

  // --- pitch mode -------------------------------------------------------------------------------
  const tour = useTour();
  const runTour = tour.start;
  const startTour = useCallback(() => {
    const hero = heroPreset(domain);
    const injection = domain.presets.find((p) => p.kind === "prompt_injection");
    const paraphrase = hero && cache?.id === hero.id ? cache.paraphrase : undefined;
    const steps = 2 + (hero ? 2 : 0) + (paraphrase ? 1 : 0) + (injection ? 1 : 0); // intro + end + optional steps
    // The newest match: earlier exchanges stay in the thread above. Wait a frame so fresh sections exist.
    const focus = (selector: string) =>
      window.setTimeout(() => {
        const all = document.querySelectorAll(selector);
        all[all.length - 1]?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 80);
    return runTour(async (t) => {
      let n = 0;
      chain.current += 1; // cancel any in-flight cache test
      t.show(++n, steps, TOUR.intro);
      focus("header");
      if (!(await t.wait(9000))) return;
      if (hero) {
        t.show(++n, steps, TOUR.trap);
        setSelected(hero.id);
        await race(hero.query, hero.id, "primary");
        if (!t.alive()) return;
        t.show(++n, steps, TOUR.verdict);
        focus('[aria-label="Verdict"]');
        if (!(await t.wait(10000))) return;
      }
      if (hero && paraphrase) {
        t.show(++n, steps, TOUR.cache);
        await race(paraphrase, hero.id, "paraphrase");
        if (!(await t.wait(7000))) return;
      }
      if (injection) {
        t.show(++n, steps, TOUR.injection);
        setSelected(injection.id);
        await race(injection.query, injection.id, "primary");
        if (!(await t.wait(8000))) return;
      }
      t.show(steps, steps, TOUR.end);
      focus('[aria-label="Cumulative scoreboard"]');
    });
  }, [domain, cache, race, runTour]);

  // `?tour=1` starts pitch mode on load (for kiosks, screen recordings and shared demo links).
  const autoTour = useSearchParams().get("tour") === "1";
  const autoStarted = useRef(false);
  useEffect(() => {
    if (!autoTour || autoStarted.current) return;
    autoStarted.current = true;
    void startTour();
  }, [autoTour, startTour]);

  const followUpReady =
    showCurrent && !!cache && lastRun?.presetId === cache.id && lastRun.variant === "primary" && eng.state.status === "done";

  // --- B2B nudge --------------------------------------------------------------------------------
  const showNudge = shouldShowNudge({
    raceFinished: finished && showCurrent,
    domain: domainId,
    visited,
    dismissed: nudgeDismissed,
  });
  const goB2B = useCallback(() => {
    switchDomain(B2B_DOMAIN, true);
    requestAnimationFrame(() => document.getElementById("query")?.focus());
  }, [switchDomain]);

  // --- embed: keep the host iframe sized to the content -----------------------------------------
  useEmbedResize(rootRef, embed, [
    kbOpen,
    optionsOpen,
    showNudge,
    domainId,
    history.length,
    showCurrent,
    finished,
    naive.state.statusHint,
    eng.state.statusHint,
    agent.state.status,
    lastRun,
  ]);

  const retrievedDocIds = useMemo(() => Array.from(new Set(eng.state.chunks.map((c) => c.doc_id))), [eng.state.chunks]);
  const empty = history.length === 0 && !showCurrent;

  return (
    <div ref={rootRef} className={`flex flex-col ${embed ? "" : "min-h-screen"} ${tour.active ? "pb-48 sm:pb-36" : ""}`}>
      <header className="sticky top-0 z-20 border-b border-line bg-bg/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5 sm:px-6">
          {!embed && <span className="font-serif text-[17px]">DualSight</span>}
          <div className="order-last w-full min-w-0 sm:order-none sm:w-auto sm:flex-1">
            <DomainSwitcher domains={domains} active={domainId} disabled={busy} onSelect={(d) => switchDomain(d)} />
          </div>
          {!embed && (
            <nav className="ml-auto flex items-center gap-1 text-[13px] sm:ml-0">
              {!empty && (
                <button type="button" onClick={newChat} disabled={busy} className="rounded-full px-3 py-1.5 text-mute hover:bg-raised hover:text-ink disabled:opacity-40">
                  New chat
                </button>
              )}
              <button
                type="button"
                onClick={toggleDocs}
                aria-expanded={kbOpen}
                aria-controls="kb-drawer"
                className="rounded-full px-3 py-1.5 text-mute hover:bg-raised hover:text-ink"
              >
                Documents
              </button>
              {STUDY_LINKED && (
                <Link href="/study" className="rounded-full px-3 py-1.5 text-mute hover:bg-raised hover:text-ink" title="The same agent on your own documents">
                  Your documents
                </Link>
              )}
              <button
                type="button"
                onClick={() => void startTour()}
                disabled={busy || tour.active}
                className="rounded-full border border-line px-3 py-1.5 hover:border-line-strong disabled:cursor-not-allowed disabled:opacity-40"
              >
                Tour
              </button>
            </nav>
          )}
        </div>
      </header>

      <div className="mx-auto w-full max-w-[1280px] flex-1 px-4 sm:px-6">
        {empty ? (
          <section className="mx-auto flex max-w-3xl flex-col justify-center py-14 sm:py-20" aria-label="Start">
            <h1 className="font-serif text-3xl leading-tight sm:text-4xl">What would you like to ask?</h1>
            <p className="mt-3 text-[15px] text-mute">
              Every question goes to three assistants at once: a plain chatbot that reads everything, DualSight, which
              looks things up and checks itself, and the DualSight Agent, which turns your question into clues and keeps
              searching until each one is backed by a passage. Same model, same documents. You compare the replies.
            </p>
            <p className="mb-3 mt-8 text-[12px] text-faint">Try one of these about {domain.title}</p>
            <StarterCards domain={domain} busy={busy} onPick={pickPreset} />
          </section>
        ) : (
          <div className="space-y-12 pb-56 pt-8">
            {history.map((t) => (
              <ChatTurn
                key={t.id}
                query={t.query}
                naive={t.naive}
                eng={t.eng}
                agent={t.agent}
                naiveMs={t.naive.totalMs}
                engMs={t.eng.totalMs}
                agentMs={t.agent?.totalMs ?? null}
                current={false}
                busy={busy}
                onCite={openCitation}
                onShowDocs={toggleDocs}
              />
            ))}
            {showCurrent && lastRun && (
              <div data-turn="current">
                <ChatTurn
                  key={runSeq.current}
                  ref={currentRef}
                  query={lastRun.query}
                  naive={naive.state}
                  eng={eng.state}
                  agent={agentInTurn ? agent.state : null}
                  naiveMs={naiveClock}
                  engMs={engClock}
                  agentMs={agentClock}
                  current
                  busy={busy}
                  onCite={openCitation}
                  onShowDocs={toggleDocs}
                  onRerun={rerun}
                />
                {followUpReady && !busy && (
                  <p className="mt-3 text-center text-[13px]">
                    <button type="button" onClick={runFollowUp} className="text-eng underline underline-offset-4">
                      Ask the same thing in different words
                    </button>
                  </p>
                )}
              </div>
            )}
            {showNudge && <B2BNudge onGo={goB2B} onDismiss={() => setNudgeDismissed(true)} />}
            {board.races > 0 && <Scoreboard board={board} onReset={resetBoard} />}
          </div>
        )}
      </div>

      <div className="sticky bottom-0 z-10 bg-gradient-to-t from-bg from-70% to-transparent pt-6">
        <div className="mx-auto max-w-3xl space-y-2 px-4 pb-3 sm:px-6">
          {!empty && <PromptCards domain={domain} selected={selected} busy={busy} onPick={pickPreset} />}
          {optionsOpen && (
            <div className="rise rounded-2xl border border-line bg-panel p-4 text-[13px] shadow-sm">
              <RaceConfigBar
                contextMode={contextMode}
                modelMode={modelMode}
                disabled={busy}
                onContext={setContextMode}
                onModel={setModelMode}
              />
              <label className="mt-4 flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={agentOn}
                  disabled={busy}
                  onChange={(e) => setAgentOn(e.target.checked)}
                  className="h-4 w-4 accent-[rgb(var(--agent))]"
                />
                <span>
                  Third contender: <span className="text-agent">DualSight Agent</span>
                  <span className="ml-2 text-[12px] text-faint">One more model call per question; switch off to save Groq capacity.</span>
                </span>
              </label>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => void runCacheTest()}
                  disabled={busy || !cache?.paraphrase}
                  className="rounded-full border border-line px-3.5 py-1.5 hover:border-line-strong disabled:cursor-not-allowed disabled:opacity-40"
                >
                  Test the memory
                </button>
                <span className="text-[12px] text-faint">Asks a question, then rewords it, so you can see the answer being reused.</span>
              </div>
              {MOCK && (
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-mute">
                  <label htmlFor="mock-flavor">Mock stream</label>
                  <select
                    id="mock-flavor"
                    defaultValue={getMockFlavor()}
                    onChange={(e) => {
                      setMockFlavor(e.target.value as ReturnType<typeof getMockFlavor>);
                      setMockTick((n) => n + 1);
                    }}
                    className="min-h-[36px] rounded-lg border border-line bg-panel px-2 text-ink"
                  >
                    {MOCK_FLAVORS.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.label}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          )}
          <PromptEditor
            domain={domain}
            value={query}
            busy={busy}
            onChange={(v) => {
              setQuery(v);
              if (selected && domain.presets.find((p) => p.id === selected)?.query !== v) setSelected(null);
            }}
            onRun={run}
          />
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-2 text-[11px] text-faint">
            <button
              type="button"
              onClick={() => setOptionsOpen((o) => !o)}
              aria-expanded={optionsOpen}
              className="text-mute hover:text-ink"
            >
              {optionsOpen ? "Hide options" : "Options"}
            </button>
            <span>Checked against an answer key in code. Example documents; not legal, tax or medical advice.</span>
          </div>
        </div>
      </div>

      {tour.view && (
        <PitchTour view={tour.view} paused={tour.paused} onPause={tour.togglePause} onNext={tour.next} onExit={tour.exit} />
      )}

      <KnowledgeDrawer
        domain={domainId}
        open={kbOpen}
        onClose={() => {
          setKbOpen(false);
          setKbFocus(null);
        }}
        retrievedDocIds={retrievedDocIds}
        focus={kbFocus}
      />
    </div>
  );
}
