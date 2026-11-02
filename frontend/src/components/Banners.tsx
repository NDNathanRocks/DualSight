"use client";

const WHY: Record<string, string> = {
  rate_limited: "Groq's free tier was too busy to answer in time",
  timeout: "Groq took too long to answer",
  upstream_error: "Groq returned an error",
};

export function DegradedBanner({ reason, busy, onRerun }: { reason: string | null; busy: boolean; onRerun: () => void }) {
  return (
    <div role="alert" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-warn/10 px-4 py-3 text-[13px]">
      <p className="min-w-0 flex-1">
        {(reason && WHY[reason]) || "The live model wasn't available"}, so both answers below are simulated. Search,
        fact-checking and scoring still ran for real. This run won&apos;t count toward your totals.
      </p>
      <button
        type="button"
        onClick={onRerun}
        disabled={busy}
        className="min-h-[40px] rounded-full border border-warn/50 px-4 text-warn transition-colors hover:bg-warn/10 disabled:cursor-not-allowed disabled:opacity-40"
      >
        Try again live
      </button>
    </div>
  );
}

export function B2BNudge({ onGo, onDismiss }: { onGo: () => void; onDismiss: () => void }) {
  return (
    <aside aria-label="Try the enterprise domain" className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-raised px-4 py-3">
      <p className="min-w-0 flex-1 text-[13px]">
        <span className="font-medium">Try it on a business problem.</span>{" "}
        <span className="text-mute">The same setup audits a vendor invoice against a contract.</span>
      </p>
      <div className="flex gap-2">
        <button type="button" onClick={onGo} className="min-h-[40px] rounded-full bg-ink px-4 text-[13px] font-medium text-bg">
          Audit an invoice
        </button>
        <button type="button" onClick={onDismiss} aria-label="Dismiss" className="min-h-[40px] min-w-[40px] rounded-full text-mute hover:text-ink">
          ✕
        </button>
      </div>
    </aside>
  );
}
