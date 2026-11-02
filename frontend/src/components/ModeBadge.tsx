import type { Mode, Provider } from "@/lib/types";

const REASONS: Record<string, string> = {
  no_key: "No Groq API key is configured",
  forced: "Demo mode was requested",
  rate_limited: "Groq's free tier was busy",
  upstream_error: "Groq returned an error",
  timeout: "Groq took too long to answer",
  live_budget: "You have run a lot of races this minute",
};

/** Honesty marker: live Groq answer or the offline simulator. */
export function ModeBadge({
  mode,
  reason,
  provider,
  model,
}: {
  mode: Mode | null;
  reason?: string | null;
  provider?: Provider | null;
  model?: string | null;
}) {
  if (!mode) return null;
  const live = mode === "live";
  const title = live
    ? `Streamed live from ${provider ?? "groq"}${model ? ` (${model})` : ""}`
    : `${reason ? (REASONS[reason] ?? reason) + ", so " : ""}the answer text is simulated. Search, checks and scoring still ran for real.`;
  return (
    <span title={title} className={`inline-flex items-center gap-1.5 text-[11px] ${live ? "text-good" : "text-warn"}`}>
      <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${live ? "bg-good" : "bg-warn"}`} />
      {live ? "Live" : "Simulated"}
    </span>
  );
}

export { REASONS as MODE_REASONS };
