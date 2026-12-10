/** Client for the private study library API (`/api/study`). The bearer token lives in localStorage on your device. */
import { SSEParser } from "./sse";
import type { AgentClue, CandidatesData, SufficiencyData, ToolCallData } from "./types";

export const STUDY_API_URL = (
  process.env.NEXT_PUBLIC_STUDY_API_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000"
).replace(/\/$/, "");
const TOKEN_KEY = "dualsight:study-token";

export interface Collection {
  id: string;
  name: string;
  documents: number;
  due: number;
}
export type DocStatus = "queued" | "parsing" | "indexing" | "ready" | "error";
export interface StudyDoc {
  id: string;
  title: string;
  filename: string;
  kind: string;
  bytes: number;
  status: DocStatus;
  error: string | null;
  pages: number | null;
  chunks: number;
  ocr_pages: number;
  flagged: number;
  source_url: string | null;
  created: number;
}
export interface Source {
  chunk_id: string;
  doc_id: string;
  doc_title: string;
  section: string;
  text: string;
  page: number | null;
  backs: string[];
}
export type AnswerMode = "llm" | "extractive" | "refused";
export interface StudyAnswer {
  answer: string;
  citations: string[];
  confidence: number;
  /** What the passages don't answer, per the answer model ("" = all of it). Absent on answers saved before it existed. */
  missing?: string;
  follow_ups: string[];
  mode: AnswerMode;
  verdict: SufficiencyData["verdict"];
  provider: string | null;
  model: string | null;
  tokens: number;
  unsupported: string[];
  sources: Source[];
  clues: AgentClue[];
  injection_removed: string[];
  style: Style;
}
export type Style = "concise" | "detailed" | "simple";
export interface HistoryItem {
  id: string;
  question: string;
  answer: StudyAnswer;
  created: number;
}
export interface Card {
  id: string;
  doc_id: string;
  doc_title: string;
  chunk_id: string;
  front: string;
  back: string;
  box: number;
  reviews: number;
}
export interface CardStats {
  total: number;
  due: number;
  learned: number;
  next_due: number | null;
}
export interface Me {
  providers: { label: string; model: string; cooling_s: number }[];
  sync: { repo: string; last_sync: number | null; error: string | null } | null;
  ingesting: number;
  limits: { max_upload_mb: number; max_pages: number };
}

export class StudyError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "StudyError";
  }
}

export const getToken = (): string | null => {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
};
export const setToken = (t: string | null) => {
  try {
    if (t) window.localStorage.setItem(TOKEN_KEY, t);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* private mode: the session lasts until the tab closes */
  }
};

/** Tokens are "<expiry>.<signature>"; an expired one is dropped without a round trip. */
export function tokenExpired(t: string | null, now = Date.now()): boolean {
  if (!t) return true;
  const exp = Number(t.split(".")[0]);
  return !Number.isFinite(exp) || exp * 1000 <= now;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  let resp: Response;
  try {
    resp = await fetch(`${STUDY_API_URL}/api/study${path}`, {
      ...init,
      cache: "no-store",
      headers: { ...(init.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...init.headers },
    });
  } catch {
    throw new StudyError("Can't reach your study server. If it has been idle, it may be waking up: try again in a minute.", 0);
  }
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* not JSON */
    }
    if (resp.status === 401) setToken(null);
    throw new StudyError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const studyApi = {
  status: () => call<{ enabled: boolean }>("/status"),
  login: async (password: string) => {
    const r = await call<{ token: string; expires: number }>("/login", json({ password }));
    setToken(r.token);
    return r;
  },
  me: () => call<Me>("/me"),
  collections: () => call<Collection[]>("/collections"),
  createCollection: (name: string) => call<{ id: string; name: string }>("/collections", json({ name })),
  renameCollection: (id: string, name: string) => call(`/collections/${id}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  deleteCollection: (id: string) => call(`/collections/${id}`, { method: "DELETE" }),
  documents: (cid: string) => call<StudyDoc[]>(`/collections/${cid}/documents`),
  upload: (cid: string, files: File[]) => {
    const fd = new FormData();
    for (const f of files) fd.append("files", f, f.name);
    return call<{ filename: string; id?: string; error?: string; duplicate?: boolean }[]>(`/collections/${cid}/documents`, {
      method: "POST",
      body: fd,
    });
  },
  addLink: (cid: string, url: string) => call<{ id: string; duplicate?: boolean }>(`/collections/${cid}/links`, json({ url })),
  document: (id: string) => call<StudyDoc & { chunks: { id: string; idx: number; page: number | null; section: string; text: string }[] }>(`/documents/${id}`),
  deleteDocument: (id: string) => call(`/documents/${id}`, { method: "DELETE" }),
  retry: (id: string) => call(`/documents/${id}/retry`, { method: "POST" }),
  history: (cid: string) => call<HistoryItem[]>(`/collections/${cid}/history`),
  clearHistory: (cid: string) => call(`/collections/${cid}/history`, { method: "DELETE" }),
  makeCards: (docId: string, count = 15) => call<{ added: number; skipped: number; error?: string }>(`/documents/${docId}/cards`, json({ count })),
  cards: (cid: string) => call<{ cards: Card[]; stats: CardStats }>(`/collections/${cid}/cards`),
  review: (id: string, grade: "again" | "good" | "easy") => call<{ box: number; due: number }>(`/cards/${id}/review`, json({ grade })),
  deleteCard: (id: string) => call(`/cards/${id}`, { method: "DELETE" }),
  /** The original upload as a blob URL (the API needs the bearer token, so a plain link can't open it).
   *  A blob URL runs on THIS origin, where the token lives, so its type is re-derived from an allowlist: a file can
   *  only ever open as a PDF, a raster image or plain text, never as HTML/SVG that could run script. */
  fileUrl: async (docId: string): Promise<{ url: string; download: boolean }> => {
    const resp = await fetch(`${STUDY_API_URL}/api/study/documents/${docId}/file`, {
      headers: { Authorization: `Bearer ${getToken() ?? ""}` },
      cache: "no-store",
    });
    if (!resp.ok) throw new StudyError(`HTTP ${resp.status}`, resp.status);
    const type = safeViewType(resp.headers.get("content-type"));
    const blob = new Blob([await resp.arrayBuffer()], { type });
    return { url: URL.createObjectURL(blob), download: type === "application/octet-stream" };
  },
};

export type AskEvent =
  | { event: "clues"; data: { clues: AgentClue[]; injection_removed: string[] } }
  | { event: "tool_call"; data: ToolCallData }
  | { event: "candidates"; data: CandidatesData }
  | { event: "sufficiency"; data: SufficiencyData }
  | { event: "evidence"; data: { chunks: Source[]; verdict: SufficiencyData["verdict"] } }
  | { event: "status"; data: { phase: string; detail: string } }
  | { event: "answer"; data: StudyAnswer }
  | { event: "done"; data: { question_id: string; total_ms: number } }
  | { event: "error"; data: { code: string; message: string } };

const ASK_EVENTS = new Set(["clues", "tool_call", "candidates", "sufficiency", "evidence", "status", "answer", "done", "error"]);

export async function streamAsk(cid: string, question: string, style: Style, onEvent: (e: AskEvent) => void, signal?: AbortSignal) {
  let resp: Response;
  try {
    resp = await fetch(`${STUDY_API_URL}/api/study/collections/${cid}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream", Authorization: `Bearer ${getToken() ?? ""}` },
      body: JSON.stringify({ question, style }),
      signal,
      cache: "no-store",
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new StudyError("Can't reach your study server. If it has been idle, it may be waking up: try again in a minute.", 0);
  }
  if (!resp.ok || !resp.body) {
    if (resp.status === 401) setToken(null);
    throw new StudyError(resp.status === 429 ? "Slow down a little: too many questions this minute." : `HTTP ${resp.status}`, resp.status);
  }
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSEParser();
  const emit = (chunk: string) => {
    for (const f of parser.push(chunk)) {
      if (!ASK_EVENTS.has(f.event)) continue;
      try {
        onEvent({ event: f.event, data: JSON.parse(f.data) } as AskEvent);
      } catch {
        /* malformed frame */
      }
    }
  };
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      emit(decoder.decode(value, { stream: true }));
    }
    emit(decoder.decode() + "\n\n");
  } finally {
    reader.releaseLock();
  }
}

/** Split an answer into text and citation markers ("[doc_ab12cd34ef56#3]", also the 【】 brackets some models use). */
export function splitCitations(text: string): ({ text: string } | { cite: string })[] {
  const out: ({ text: string } | { cite: string })[] = [];
  const rx = /[[【]\s*((?:doc_[0-9a-f]{12}#\d+)(?:\s*[,;]\s*doc_[0-9a-f]{12}#\d+)*)\s*[\]】]/g;
  let last = 0;
  for (let m = rx.exec(text); m; m = rx.exec(text)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index) });
    for (const id of (m[1] ?? "").split(/\s*[,;]\s*/)) out.push({ cite: id });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

const VIEWABLE = ["application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain"];

/** Map a server content type to one that is safe to open from a same-origin blob; anything else downloads. */
export function safeViewType(header: string | null): string {
  const t = (header ?? "").split(";")[0]?.trim().toLowerCase() ?? "";
  return VIEWABLE.includes(t) ? t : "application/octet-stream";
}

export function fmtBytes(n: number): string {
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function fmtDue(ts: number | null, now = Date.now() / 1000): string {
  if (ts === null) return "no cards scheduled";
  const d = ts - now;
  if (d <= 0) return "now";
  if (d < 3600) return `in ${Math.ceil(d / 60)} min`;
  if (d < 86400) return `in ${Math.round(d / 3600)} h`;
  return `in ${Math.round(d / 86400)} days`;
}
