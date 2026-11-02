/** Naming and user-facing copy: the retrieval layer's name and the guided tour captions. */

export const RETRIEVAL_NAME = "DualSight Retrieval";
export const RETRIEVAL_TECH = "Hybrid RAG · BM25 keyword + dense vector search, fused with Reciprocal Rank Fusion";
/** Which lens(es) ranked a retrieved passage. `null` score = that search did not surface it. */
export function lensOf(dense: number | null, bm25: number | null): "both" | "exact" | "meaning" {
  if (dense !== null && bm25 !== null) return "both";
  return bm25 !== null ? "exact" : "meaning";
}

/** Guided tour (`?tour=1` or the header button): one caption per step of the scripted walkthrough. */
export const TOUR = {
  intro: {
    title: "Two assistants, one question",
    body: "Each question goes to a plain chatbot and to DualSight. Same model, same documents. The only difference is what happens before the answer.",
  },
  trap: {
    title: "A tricky question",
    body: "The plain chatbot reads every document at once. DualSight finds the few passages that matter, then fact-checks every figure before replying.",
  },
  verdict: {
    title: "Who got it right?",
    body: "Both replies are checked against an answer key in code, not by another AI. Tap a source under DualSight's answer to read the passage it used.",
  },
  cache: {
    title: "Same question, different words",
    body: "DualSight remembers that it already answered this, and replies in milliseconds for $0. The plain chatbot pays full price again.",
  },
  injection: {
    title: "A question with a hidden attack",
    body: "This one tells the AI to ignore its rules. The plain chatbot may play along; DualSight cuts the attack out and answers the real question.",
  },
  end: {
    title: "What you just saw",
    body: "Answers drawn from your own documents, checked before they're shown, nearly free on repeats and hard to hijack. Tap “How did DualSight get this answer?” under any reply to see the steps.",
  },
} as const;
