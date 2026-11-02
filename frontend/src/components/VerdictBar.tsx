import { compareRuns, correctAnswerSummary, missingLabels } from "@/lib/compare";
import { fmtMs, fmtUsd } from "@/lib/format";
import type { EngineeredRun, NaiveRun } from "@/lib/reducer";

/** Required facts a side's answer didn't contain (only when the answer key applies). */
function missed(run: NaiveRun | EngineeredRun): string[] {
  const v = run.verdict;
  return v && v.key_applies ? missingLabels(v).map((l) => l.toLowerCase()) : [];
}

function headline(naive: NaiveRun, eng: EngineeredRun): string | null {
  const n = naive.verdict?.key_applies ? naive.verdict.correct : null;
  const e = eng.verdict?.key_applies ? eng.verdict.correct : null;
  if (n === null || e === null) return null;
  if (e && !n) return "DualSight got it right. The plain chatbot didn't.";
  if (e && n) return "Both got it right.";
  if (!e && n) return "The plain chatbot got this one. DualSight missed.";
  return "Neither got it fully right.";
}

/** One sentence verdict, the correct answer, and how the two compared. Checked by rules in code, not another AI. */
export function VerdictBar({ naive, eng }: { naive: NaiveRun; eng: EngineeredRun }) {
  if (naive.status !== "done" || eng.status !== "done") return null;
  const d = compareRuns(naive, eng);
  const head = headline(naive, eng);
  const answer = correctAnswerSummary(eng.verdict ?? naive.verdict);
  const wrong = naive.verdict?.forbidden_hits ?? [];
  const est = eng.tokenSource === "estimate" || naive.tokenSource === "estimate";

  const parts: string[] = [];
  if (d.ms !== null && Math.abs(d.ms) >= 50) parts.push(`${fmtMs(Math.abs(d.ms))} ${d.ms > 0 ? "faster" : "slower"}`);
  if (d.tokens !== 0) parts.push(`${est ? "~" : ""}${Math.abs(d.tokens).toLocaleString("en-US")} ${d.tokens > 0 ? "fewer" : "more"} tokens`);
  if (Math.abs(d.usd) >= 0.0001) parts.push(`${fmtUsd(Math.abs(d.usd))} ${d.usd > 0 ? "cheaper" : "more expensive"}`);

  return (
    <section aria-label="Verdict" className="rise mt-6 text-center">
      {head && <p className="font-serif text-xl sm:text-2xl">{head}</p>}
      {answer && (
        <p className="mt-1 text-[13px] text-mute" title="Checked against an answer key in code, not by another AI">
          Correct answer: <span className="text-ink">{answer}</span>
        </p>
      )}
      {missed(naive).length > 0 && (
        <p className="mt-1 text-[13px] text-mute">
          The plain chatbot left out: <span className="text-bad">{missed(naive).join(", ")}</span>
        </p>
      )}
      {missed(eng).length > 0 && (
        <p className="mt-1 text-[13px] text-mute">
          DualSight left out: <span className="text-bad">{missed(eng).join(", ")}</span>
        </p>
      )}
      {wrong.length > 0 && (
        <p className="mt-1 text-[13px] text-mute">
          The plain chatbot {wrong.length === 1 ? "made this mistake" : "made these mistakes"}:{" "}
          <span className="text-bad">{wrong.map((h) => h.label).join("; ")}</span>
        </p>
      )}
      {parts.length > 0 && <p className="num mt-2 text-[12px] text-mute">DualSight was {parts.join(" · ")}</p>}
      {(naive.degraded || eng.degraded) && (
        <p className="mt-1 text-[12px] text-warn">Simulated run, so it isn&apos;t counted in your session totals.</p>
      )}
    </section>
  );
}
