import type { ReactNode } from "react";
import { fmtMs, fmtTokens, fmtUsd } from "@/lib/format";
import type { EngineeredRun, NaiveRun } from "@/lib/reducer";
import { ModeBadge } from "./ModeBadge";
import { StatusHint } from "./ui";

type AnyRun = NaiveRun | EngineeredRun;
type Tone = "naive" | "eng" | "agent";
const AVATAR: Record<Tone, string> = { naive: "bg-naive/15 text-naive", eng: "bg-eng text-bg", agent: "bg-agent text-bg" };
const BORDER: Record<Tone, string> = { naive: "border-line", eng: "border-eng/30", agent: "border-agent/30" };

/** An assistant reply: avatar and name, the message itself, and one quiet line of numbers once it starts. */
export function AnswerShell({
  label,
  tone,
  title,
  subtitle,
  run,
  footer,
  children,
}: {
  label: string;
  tone: Tone;
  title: string;
  subtitle: string;
  run: AnyRun;
  footer?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label={label} className="flex min-w-0 flex-col">
      <header className="mb-2 flex items-center gap-2.5 px-1">
        <span
          aria-hidden
          className={`grid h-7 w-7 shrink-0 place-items-center rounded-full font-serif text-[14px] ${AVATAR[tone]}`}
        >
          {title.charAt(0)}
        </span>
        <div className="min-w-0 flex-1 leading-tight">
          <h2 className="text-[14px] font-medium">{title}</h2>
          <p className="truncate text-[12px] text-faint">{subtitle}</p>
        </div>
        <ModeBadge mode={run.mode} reason={run.fallbackReason} provider={run.provider} model={run.model} />
      </header>
      <div
        className={`flex min-h-[8rem] flex-1 flex-col rounded-3xl rounded-tl-lg border bg-panel ${BORDER[tone]}`}
      >
        <StatusHint hint={run.statusHint} />
        <div className="flex-1 px-5 py-4">{children}</div>
        {run.error && (
          <p role="alert" className="mx-5 mb-3 rounded-lg bg-bad/10 px-3 py-2 text-[12px] text-bad">
            {run.error}
          </p>
        )}
        {run.status !== "idle" && run.status !== "running" && (
          <footer className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line px-5 py-2.5 text-[12px] text-mute">
            {footer}
          </footer>
        )}
      </div>
    </section>
  );
}

export function MetaLine({ run, elapsedMs }: { run: AnyRun; elapsedMs: number | null }) {
  const tokens = run.promptTokens + run.completionTokens;
  return (
    <span className="num" title="Time to answer · tokens used · cost at $15 per million tokens">
      {fmtMs(elapsedMs)} · {fmtTokens(tokens, run.tokenSource)} tokens · {fmtUsd(run.costUsd)}
    </span>
  );
}
