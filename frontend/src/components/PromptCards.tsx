"use client";

import { useEffect, useRef } from "react";
import { KIND_LABEL, orderedPresets } from "@/lib/domains";
import type { DomainInfo, DomainPreset, PresetId, PresetKind } from "@/lib/types";

export const MAX_QUERY = 2000;

const CHIP_LABEL: Record<PresetKind, string> = {
  hallucination_trap: "A tricky question",
  tier1_router: "A simple question",
  prompt_injection: "A question with a hidden attack",
};

const preview = (q: string, n = 90) => (q.length <= n ? q : `${q.slice(0, q.lastIndexOf(" ", n) > 40 ? q.lastIndexOf(" ", n) : n)}…`);

/** Empty-thread starters: one card per example question, like a chat app's suggested prompts. */
export function StarterCards({
  domain,
  busy,
  onPick,
}: {
  domain: DomainInfo;
  busy: boolean;
  onPick: (p: DomainPreset) => void;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-3" role="group" aria-label={`${domain.title} example questions`}>
      {orderedPresets(domain).map((p) => (
        <button
          key={p.id}
          type="button"
          data-testid="prompt-card"
          onClick={() => onPick(p)}
          disabled={busy}
          title={`${p.title}: ${p.tagline}`}
          className="flex min-h-[44px] flex-col gap-1 rounded-2xl border border-line bg-panel px-4 py-3 text-left transition-colors hover:border-line-strong disabled:cursor-not-allowed disabled:opacity-50"
        >
          <span className="text-[13px] font-medium">{CHIP_LABEL[p.kind] ?? KIND_LABEL[p.kind]}</span>
          <span className="text-[12px] leading-snug text-mute">{preview(p.query)}</span>
        </button>
      ))}
    </div>
  );
}

/** Compact one-tap chips shown above the composer once the thread has started. */
export function PromptCards({
  domain,
  selected,
  busy,
  onPick,
}: {
  domain: DomainInfo;
  selected: PresetId | null;
  busy: boolean;
  onPick: (p: DomainPreset) => void;
}) {
  return (
    <div className="no-scrollbar -mx-1 flex gap-2 overflow-x-auto px-1" role="group" aria-label={`${domain.title} example questions`}>
      {orderedPresets(domain).map((p) => (
        <button
          key={p.id}
          type="button"
          onClick={() => onPick(p)}
          disabled={busy}
          aria-pressed={selected === p.id}
          title={`${p.title}: ${p.tagline}`}
          className="min-h-[34px] shrink-0 whitespace-nowrap rounded-full border border-line bg-panel px-3 text-[12px] text-mute transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
        >
          {CHIP_LABEL[p.kind] ?? KIND_LABEL[p.kind]}
        </button>
      ))}
    </div>
  );
}

/** The message box. Enter sends, Shift+Enter adds a line; it grows with the text up to a few lines. */
export function PromptEditor({
  domain,
  value,
  busy,
  onChange,
  onRun,
}: {
  domain: DomainInfo;
  value: string;
  busy: boolean;
  onChange: (v: string) => void;
  onRun: () => void;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);
  const send = () => {
    if (value.trim() && !busy) onRun();
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
      className="flex items-end gap-2 rounded-3xl border border-line bg-panel p-2 pl-4 shadow-sm focus-within:border-line-strong"
    >
      <label htmlFor="query" className="sr-only">
        Message
      </label>
      <textarea
        ref={ref}
        id="query"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            send();
          }
        }}
        maxLength={MAX_QUERY}
        rows={1}
        placeholder={`Ask about ${domain.title}…`}
        className="scroll-thin max-h-[200px] min-h-[40px] flex-1 resize-none bg-transparent py-2 text-[15px] leading-relaxed outline-none focus-visible:outline-none placeholder:text-faint"
      />
      <button
        type="submit"
        disabled={busy || !value.trim()}
        aria-label={busy ? "Answering" : "Send"}
        className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-ink text-bg transition-opacity disabled:cursor-not-allowed disabled:opacity-25"
      >
        {busy ? (
          <span aria-hidden className="h-3 w-3 rounded-sm bg-bg" />
        ) : (
          <svg aria-hidden viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 19V5M5 12l7-7 7 7" />
          </svg>
        )}
      </button>
    </form>
  );
}
