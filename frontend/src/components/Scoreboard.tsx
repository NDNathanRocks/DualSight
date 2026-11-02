import { fmtMs, fmtUsd } from "@/lib/format";
import { costPerCorrect, type Scoreboard as Board } from "@/lib/scoreboard";

/** Running totals for this browser session, in one line. Simulated races are excluded upstream. */
export function Scoreboard({ board, onReset }: { board: Board; onReset: () => void }) {
  const naiveCpc = costPerCorrect(board.naive);
  const engCpc = costPerCorrect(board.eng);
  const lat = board.latencySavedMs;
  const cpc = (v: number | null) => (v === null ? "no correct answers yet" : `${fmtUsd(v)} per correct answer`);
  return (
    <section aria-label="Cumulative scoreboard" className="rounded-xl bg-raised/60 px-4 py-3 text-[13px] text-mute">
      <p>
        <span className="text-ink">
          DualSight {board.eng.correct} of {board.judged}
        </span>{" "}
        right vs the plain chatbot&apos;s{" "}
        <span className="text-ink">
          {board.naive.correct} of {board.judged}
        </span>
        {board.judged > 0 && (
          <>
            {" "}
            ({cpc(engCpc)} vs {cpc(naiveCpc)})
          </>
        )}
        .
        {board.hallucinationsPrevented > 0 && ` ${board.hallucinationsPrevented} wrong claims caught before they were shown.`}
        {board.races > 0 && ` ${fmtMs(Math.abs(lat))} ${lat >= 0 ? "saved" : "slower"} overall.`}{" "}
        <button type="button" onClick={onReset} className="text-faint underline underline-offset-4 hover:text-ink">
          Reset
        </button>
      </p>
    </section>
  );
}
