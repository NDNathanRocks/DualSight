"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { StudyError, fmtBytes, studyApi, type StudyDoc } from "@/lib/study";

const ACCEPT = ".pdf,.docx,.pptx,.xlsx,.txt,.md,.markdown,.csv,.html,.htm,.png,.jpg,.jpeg,.webp,.heic,.heif,.tif,.tiff,.gif,.bmp";
const STATUS: Record<StudyDoc["status"], string> = {
  queued: "Waiting",
  parsing: "Reading",
  indexing: "Indexing",
  ready: "Ready",
  error: "Failed",
};
const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const KIND: Record<string, string> = { pdf: "PDF", docx: "Word", pptx: "Slides", xlsx: "Sheet", image: "Photo", html: "Web", text: "Text" };

function DocRow({ d, carding, onChange, onCards }: { d: StudyDoc; carding: boolean; onChange: () => void; onCards: (d: StudyDoc) => void }) {
  const busy = d.status !== "ready" && d.status !== "error";
  const del = async () => {
    if (!window.confirm(`Delete "${d.title}"? Its flashcards are deleted too.`)) return;
    await studyApi.deleteDocument(d.id);
    onChange();
  };
  return (
    <li className="flex items-start gap-3 rounded-2xl border border-line bg-panel px-4 py-3">
      <span className="mt-0.5 shrink-0 rounded-md bg-raised px-1.5 py-0.5 text-[11px] text-mute">{KIND[d.kind] ?? d.kind}</span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium" title={d.filename}>
          {d.title}
        </p>
        <p className="mt-0.5 flex flex-wrap gap-x-2 text-[12px] text-faint">
          <span className={d.status === "error" ? "text-bad" : busy ? "text-agent" : ""}>
            {busy && <span className="mr-1 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-agent align-middle" />}
            {STATUS[d.status]}
          </span>
          {d.pages && (d.kind !== "image" || d.pages > 1) ? <span className="num">{plural(d.pages, "page")}</span> : null}
          {d.status === "ready" && <span className="num">{plural(d.chunks, "passage")}</span>}
          {d.ocr_pages > 0 && <span>{d.kind === "image" && d.pages === 1 ? "read by OCR" : `${plural(d.ocr_pages, "page")} read by OCR`}</span>}
          {d.flagged > 0 && (
            <span title="Sentences that looked like instructions to an AI were removed">{plural(d.flagged, "suspicious line")} removed</span>
          )}
          <span className="num">{fmtBytes(d.bytes)}</span>
        </p>
        {d.error && <p className="mt-1 text-[12px] text-bad">{d.error}</p>}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1 text-[12px] sm:flex-row sm:items-center sm:gap-3">
        {d.status === "ready" && (
          <button type="button" disabled={carding} onClick={() => onCards(d)} className="text-agent hover:underline disabled:no-underline disabled:opacity-60">
            {carding ? "Writing cards…" : "Make flashcards"}
          </button>
        )}
        {d.status === "error" && (
          <button type="button" onClick={() => void studyApi.retry(d.id).then(onChange)} className="text-agent hover:underline">
            Retry
          </button>
        )}
        <button type="button" onClick={() => void del()} className="text-faint hover:text-bad">
          Delete
        </button>
      </div>
    </li>
  );
}

export function LibraryView({
  cid,
  onCount,
  onCardsAdded,
}: {
  cid: string;
  onCount: (ready: number, total: number) => void;
  onCardsAdded: () => void;
}) {
  const [docs, setDocs] = useState<StudyDoc[] | null>(null);
  // `progress` messages ("Reading them now…") clear themselves once every document is ready or failed.
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string; progress?: boolean } | null>(null);
  const [carding, setCarding] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [url, setUrl] = useState("");
  const [drag, setDrag] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const camRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const d = await studyApi.documents(cid);
      setDocs(d);
      onCount(d.filter((x) => x.status === "ready").length, d.length);
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof StudyError ? e.message : "Couldn't load your documents." });
    }
  }, [cid, onCount]);

  useEffect(() => {
    setDocs(null);
    void load();
  }, [load]);

  // Poll while anything is still being read; stop as soon as everything is ready or failed.
  const pending = docs?.some((d) => d.status !== "ready" && d.status !== "error") ?? false;
  // Runs on every fresh document list, so a file that was ready before the first poll also clears it.
  useEffect(() => {
    if (docs && !pending) setMsg((m) => (m?.progress ? null : m));
  }, [docs, pending]);
  useEffect(() => {
    if (!pending) return;
    const t = window.setInterval(() => void load(), 2000);
    return () => window.clearInterval(t);
  }, [pending, load]);

  const upload = async (files: File[]) => {
    if (!files.length) return;
    setUploading(true);
    setMsg(null);
    try {
      const out: { filename: string; error?: string; duplicate?: boolean }[] = [];
      for (let i = 0; i < files.length; i += 10) out.push(...(await studyApi.upload(cid, files.slice(i, i + 10))));
      const bad = out.filter((r) => r.error);
      const dup = out.filter((r) => r.duplicate).length;
      const ok = out.length - bad.length - dup;
      const rejected = bad.map((b) => `${b.filename}: ${b.error}`).join(" · ");
      setMsg(
        bad.length
          ? { tone: "bad", text: ok ? `${plural(ok, "file")} added and being read. Not added: ${rejected}` : rejected }
          : ok
            ? { tone: "ok", text: `${ok} added${dup ? `, ${dup} already in this collection` : ""}. Reading them now…`, progress: true }
            : { tone: "ok", text: dup === 1 ? "That file is already in this collection." : "Those files are already in this collection." },
      );
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof StudyError ? e.message : "Upload failed." });
    } finally {
      setUploading(false);
      void load();
    }
  };

  const addLink = async () => {
    const u = url.trim();
    if (!u) return;
    setUploading(true);
    setMsg(null);
    try {
      const r = await studyApi.addLink(cid, /^https?:\/\//i.test(u) ? u : `https://${u}`);
      setMsg(r.duplicate ? { tone: "ok", text: "That page is already here." } : { tone: "ok", text: "Page added. Reading it now…", progress: true });
      setUrl("");
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof StudyError ? e.message : "Couldn't fetch that page." });
    } finally {
      setUploading(false);
      void load();
    }
  };

  const cards = async (d: StudyDoc) => {
    if (carding) return;
    setCarding(d.id);
    setMsg({ tone: "ok", text: `Writing flashcards from "${d.title}"… this takes a few seconds.` });
    try {
      const r = await studyApi.makeCards(d.id, 15);
      setMsg(
        r.error
          ? { tone: "bad", text: r.error }
          : r.added === 0
            ? { tone: "bad", text: "No flashcards could be written from this document: the text may be too short or mostly figures." }
            : {
                tone: "ok",
                text: `${plural(r.added, "flashcard")} added${r.skipped ? ` (${r.skipped} dropped: not supported by the text)` : ""}. Open Review to study them.`,
              },
      );
      onCardsAdded();
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof StudyError ? e.message : "Couldn't make flashcards." });
    } finally {
      setCarding(null);
    }
  };

  return (
    <div className="space-y-5 py-4">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          void upload(Array.from(e.dataTransfer.files));
        }}
        className={`rounded-3xl border-2 border-dashed p-6 text-center ${drag ? "border-agent bg-agent/5" : "border-line"}`}
      >
        <p className="font-medium">Add notes, slides, readings or photos of pages</p>
        <p className="mt-1 text-[13px] text-mute">PDF, Word, PowerPoint, Excel, text and web pages, plus photos and scans (JPG, PNG, HEIC, TIFF), read with OCR.</p>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          <button
            type="button"
            disabled={uploading}
            onClick={() => fileRef.current?.click()}
            className="rounded-full bg-agent px-4 py-2 text-[14px] text-bg disabled:opacity-50"
          >
            {uploading ? "Uploading…" : "Choose files"}
          </button>
          <button
            type="button"
            disabled={uploading}
            onClick={() => camRef.current?.click()}
            className="rounded-full border border-line px-4 py-2 text-[14px] hover:border-line-strong disabled:opacity-50"
          >
            Take a photo
          </button>
        </div>
        <input ref={fileRef} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => {
          void upload(Array.from(e.target.files ?? []));
          e.target.value = "";
        }} />
        <input ref={camRef} type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => {
          void upload(Array.from(e.target.files ?? []));
          e.target.value = "";
        }} />
        <form
          className="mx-auto mt-4 flex max-w-md gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void addLink();
          }}
        >
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="…or paste a link"
            inputMode="url"
            aria-label="Link to add"
            className="min-w-0 flex-1 rounded-full border border-line bg-panel px-4 py-2 text-[14px] outline-none focus:border-agent/50"
          />
          <button type="submit" disabled={uploading || !url.trim()} className="rounded-full border border-line px-3 text-[14px] disabled:opacity-40">
            Add
          </button>
        </form>
      </div>

      {msg && (
        <p role="status" className={`rounded-2xl px-4 py-2 text-[13px] ${msg.tone === "bad" ? "bg-bad/10 text-bad" : "bg-good/10 text-good"}`}>
          {msg.text}
        </p>
      )}

      {docs === null ? (
        <p className="text-[13px] text-mute">Loading…</p>
      ) : docs.length === 0 ? (
        <p className="text-center text-[13px] text-mute">No documents in this collection yet.</p>
      ) : (
        <ul className="space-y-2">
          {docs.map((d) => (
            <DocRow key={d.id} d={d} carding={carding === d.id} onChange={() => void load()} onCards={(x) => void cards(x)} />
          ))}
        </ul>
      )}
    </div>
  );
}
