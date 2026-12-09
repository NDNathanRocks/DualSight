/**
 * The honest answer to "can't a chatbot with a big context window do this?". Figures come from docs/agent-eval.md
 * (52 questions, rerun with `python -m app.eval.agent`); keep the two in step.
 */
export const WHY_NOT = {
  points: [
    {
      title: "For one short document, mostly yes",
      body: "The plain chatbot reads every document here, and on a small, clean set it is often right. These knowledge bases are only ~3,000 tokens.",
    },
    {
      title: "It can't tell you when the answer isn't there",
      body: "Asked about a topic the documents never cover, the agent flags the gap on most of our test questions and, for a third of them, declines before calling the model at all, at no cost. A chatbot answers anyway.",
    },
    {
      title: "Every figure is checked",
      body: "DualSight and the agent recompute every number against the passages before you see it. A chatbot's figures are only as good as its reading.",
    },
    {
      title: "It scales, and it's auditable",
      body: "The agent sends ~1,100 tokens of evidence instead of the whole library, so it still works when the documents don't fit in a prompt, keeps cost per correct answer down, and shows which passage backs each part of the answer.",
    },
  ],
} as const;

export function WhyNotChatbot() {
  return (
    <section aria-label="Why not just a chatbot?" className="rise mx-auto max-w-3xl rounded-2xl border border-line bg-panel p-5">
      <h3 className="font-serif text-lg">Why not just a chatbot?</h3>
      <dl className="mt-3 grid gap-4 sm:grid-cols-2">
        {WHY_NOT.points.map((p) => (
          <div key={p.title}>
            <dt className="text-[14px] font-medium">{p.title}</dt>
            <dd className="mt-1 text-[13px] text-mute">{p.body}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-4 text-[12px] text-faint">
        Measured on 52 test questions, including the ones where the agent loses or isn&apos;t worth its cost: see
        docs/agent-eval.md in the repository.
      </p>
    </section>
  );
}
