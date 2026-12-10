"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { StudyError, getToken, setToken, studyApi, tokenExpired, type Collection } from "@/lib/study";
import { AskView } from "./AskView";
import { LibraryView } from "./LibraryView";
import { ReviewView } from "./ReviewView";

type Tab = "ask" | "library" | "review";
const LAST_COLLECTION = "dualsight:study-collection";

function Login({ onIn }: { onIn: () => void }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await studyApi.login(pw);
      onIn();
    } catch (e) {
      setErr(e instanceof StudyError ? e.message : "Sign-in failed.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="grid min-h-[100dvh] place-items-center px-5">
      <form
        className="w-full max-w-sm space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div>
          <h1 className="font-serif text-3xl">Study</h1>
          <p className="mt-1 text-[14px] text-mute">Your private library. Ask your notes, review flashcards.</p>
          <p className="mt-1 text-[12px] text-faint">
            Powered by the DualSight Agent.{" "}
            <Link href="/" className="underline hover:text-ink">
              See how it compares with a plain chatbot
            </Link>
          </p>
        </div>
        <input
          type="password"
          value={pw}
          onChange={(e) => setPw(e.target.value)}
          autoComplete="current-password"
          placeholder="Password"
          aria-label="Password"
          autoFocus
          className="w-full rounded-2xl border border-line bg-panel px-4 py-3 text-[16px] outline-none focus:border-agent/50"
        />
        {err && <p className="text-[13px] text-bad">{err}</p>}
        <button type="submit" disabled={busy || !pw} className="w-full rounded-2xl bg-agent py-3 text-[15px] text-bg disabled:opacity-50">
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}

function CollectionPicker({
  cols,
  cid,
  onPick,
  onChanged,
}: {
  cols: Collection[];
  cid: string;
  onPick: (id: string) => void;
  onChanged: (select?: string) => void;
}) {
  const current = cols.find((c) => c.id === cid);
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (menu.current?.open && !menu.current.contains(e.target as Node)) menu.current.open = false;
    };
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, []);
  const shut = () => {
    if (menu.current) menu.current.open = false;
  };
  const add = async () => {
    const name = window.prompt("Name for the new collection (e.g. a course or module):")?.trim();
    if (!name) return;
    const c = await studyApi.createCollection(name.slice(0, 80));
    onChanged(c.id);
  };
  const rename = async () => {
    shut();
    if (!current) return;
    const name = window.prompt("Rename collection:", current.name)?.trim();
    if (!name || name === current.name) return;
    await studyApi.renameCollection(current.id, name.slice(0, 80));
    onChanged();
  };
  const remove = async () => {
    shut();
    if (!current) return;
    if (!window.confirm(`Delete "${current.name}" with all ${current.documents} documents, questions and flashcards? This can't be undone.`)) return;
    await studyApi.deleteCollection(current.id);
    onChanged(cols.find((c) => c.id !== current.id)?.id);
  };
  return (
    <div className="flex min-w-0 items-center gap-1">
      <select
        value={cid}
        onChange={(e) => (e.target.value === "__new" ? void add() : onPick(e.target.value))}
        aria-label="Collection"
        className="min-w-0 max-w-[48vw] truncate rounded-full border border-line bg-panel py-1.5 pl-3 pr-7 text-[14px] font-medium sm:max-w-xs"
      >
        {cols.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name} ({c.documents})
          </option>
        ))}
        <option value="__new">+ New collection…</option>
      </select>
      <details ref={menu} className="relative">
        <summary className="cursor-pointer list-none rounded-full px-2 py-1 text-mute hover:bg-raised" aria-label="Collection options">
          ⋯
        </summary>
        <div className="absolute left-0 z-20 mt-1 w-40 rounded-xl border border-line bg-panel p-1 text-[13px] shadow-lg">
          <button type="button" onClick={() => void rename()} className="block w-full rounded-lg px-3 py-1.5 text-left hover:bg-raised">
            Rename
          </button>
          <button type="button" onClick={() => void remove()} className="block w-full rounded-lg px-3 py-1.5 text-left text-bad hover:bg-raised">
            Delete
          </button>
        </div>
      </details>
    </div>
  );
}

export function StudyApp() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [cols, setCols] = useState<Collection[]>([]);
  const [cid, setCid] = useState<string>("");
  const [tab, setTab] = useState<Tab>("ask");
  const [ready, setReady] = useState(0);
  const [due, setDue] = useState(0);
  const [err, setErr] = useState<string | null>(null);

  const loadCols = useCallback(async (select?: string) => {
    try {
      const c = await studyApi.collections();
      setCols(c);
      const saved = select ?? window.localStorage.getItem(LAST_COLLECTION) ?? "";
      const pick = c.find((x) => x.id === saved)?.id ?? c[0]?.id ?? "";
      setCid(pick);
      const cur = c.find((x) => x.id === pick);
      setReady(cur?.documents ?? 0);
      setDue(cur?.due ?? 0);
      setErr(null);
    } catch (e) {
      if (e instanceof StudyError && e.status === 401) setAuthed(false);
      else setErr(e instanceof StudyError ? e.message : "Couldn't reach your study server.");
    }
  }, []);

  useEffect(() => {
    studyApi
      .status()
      .then((s) => setEnabled(s.enabled))
      // 404: the backend predates the study library (or isn't one). Anything else, e.g. a sleeping Space: unknown.
      .catch((e) => setEnabled(e instanceof StudyError && e.status === 404 ? false : null));
    const t = getToken();
    if (tokenExpired(t)) {
      setToken(null);
      setAuthed(false);
    } else setAuthed(true);
  }, []);

  useEffect(() => {
    if (authed) void loadCols();
  }, [authed, loadCols]);

  useEffect(() => {
    if (cid) window.localStorage.setItem(LAST_COLLECTION, cid);
  }, [cid]);

  // Refresh document counts and the due-card badge whenever you switch sections.
  useEffect(() => {
    if (authed && cid) void loadCols(cid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  const onCount = useCallback(
    (n: number, total: number) => {
      setReady(n);
      setCols((cs) => cs.map((c) => (c.id === cid ? { ...c, documents: total } : c)));
    },
    [cid],
  );
  const onDue = useCallback(
    (n: number) => {
      setDue(n);
      setCols((cs) => cs.map((c) => (c.id === cid ? { ...c, due: n } : c)));
    },
    [cid],
  );

  if (enabled === false)
    return (
      <main className="grid min-h-[100dvh] place-items-center px-6 text-center">
        <div className="max-w-md">
          <h1 className="font-serif text-2xl">The study library isn&apos;t enabled on this server</h1>
          <p className="mt-2 text-[14px] text-mute">
            Set <code>STUDY_PASSWORD</code> on your backend (see docs/study-deploy.md) and point{" "}
            <code>NEXT_PUBLIC_STUDY_API_URL</code> at it.
          </p>
          <Link href="/" className="mt-4 inline-block text-[14px] underline">
            Back to the DualSight demo
          </Link>
        </div>
      </main>
    );
  if (authed === null) return null;
  if (!authed) return <Login onIn={() => setAuthed(true)} />;

  const TABS: { id: Tab; label: string; badge?: number }[] = [
    { id: "ask", label: "Ask" },
    { id: "library", label: "Library" },
    { id: "review", label: "Review", badge: due },
  ];

  return (
    <div className="min-h-[100dvh]">
      <header className="sticky top-0 z-20 border-b border-line bg-bg/90 backdrop-blur pt-[env(safe-area-inset-top)]">
        <div className="mx-auto flex max-w-3xl items-center gap-2 px-3 py-2 sm:px-6">
          {cols.length > 0 && <CollectionPicker cols={cols} cid={cid} onPick={setCid} onChanged={(s) => void loadCols(s)} />}
          <span className="flex-1" />
          <button
            type="button"
            onClick={() => {
              setToken(null);
              setAuthed(false);
            }}
            className="rounded-full px-2 py-1 text-[12px] text-faint hover:text-ink"
          >
            Sign out
          </button>
        </div>
        <nav className="mx-auto flex max-w-3xl gap-1 px-3 pb-2 sm:px-6" aria-label="Study sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              aria-current={tab === t.id ? "page" : undefined}
              className={`rounded-full px-3.5 py-1.5 text-[14px] ${tab === t.id ? "bg-ink text-bg" : "text-mute hover:bg-raised"}`}
            >
              {t.label}
              {t.badge ? <span className="num ml-1.5 rounded-full bg-agent px-1.5 text-[11px] text-bg">{t.badge}</span> : null}
            </button>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-3xl px-3 sm:px-6">
        {err && (
          <div className="mt-4 rounded-2xl bg-bad/10 px-4 py-3 text-[13px] text-bad">
            {err}{" "}
            <button type="button" className="underline" onClick={() => void loadCols()}>
              Retry
            </button>
          </div>
        )}
        {!cid && !err && (
          <p className="flex items-center justify-center gap-2 py-16 text-[13px] text-mute">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-agent" /> Opening your library…
          </p>
        )}
        {cid && tab === "ask" && <AskView cid={cid} hasDocs={ready > 0} onNeedDocs={() => setTab("library")} />}
        {cid && tab === "library" && <LibraryView cid={cid} onCount={onCount} onCardsAdded={() => void loadCols(cid)} />}
        {cid && tab === "review" && <ReviewView cid={cid} onDue={onDue} />}
      </main>
    </div>
  );
}
