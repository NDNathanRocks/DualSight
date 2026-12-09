# How DualSight works, in plain language

Every question you ask goes to three assistants. All three use the same AI model and the same documents. What differs is what each one does *before* the model writes a word.

| | Plain chatbot | DualSight | DualSight Agent |
|---|---|---|---|
| What the model reads | Every document, every time | The 2–4 passages one search finds | The passages that back each part of your question, found over 1–3 rounds of search |
| Checks its figures | No | Yes | Yes |
| Says "not enough evidence" | Rarely; it answers anyway | Sometimes | By design, and without calling the model when nothing matches |
| Best at | Short, clean document sets | Fast, cheap single-topic questions | Questions with several parts, and questions the documents can't answer |

## The agent, step by step

Take this question:

> My Air Canada flight was delayed 6.5 hours by a crew shortage, and a gate agent told me EU261 gives €600. I'm travelling alone. What's my cash payout, and if both my bags ($35 each) arrived 30 hours late, what's the total?

### 1. The question becomes clues

The agent splits the question into the parts an answer has to be backed by. Each part becomes a chip at the top of its reply:

```
C1 flight delayed 6.5 hours by a crew shortage
C2 a gate agent said EU261 gives €600
C3 travelling alone
C4 what's my cash payout
C5 both bags ($35 each) arrived 30 hours late, what's the total
```

The numbers you typed (6.5 hours, €600, $35, 30 hours) are listed under the chips as **"You told it"**. They are inputs to the answer, so the agent never searches for them. A year or a code you mention (2023, RTB-7) is different: it is a **hard constraint**. A passage about 2025 cannot back a question about 2023, however similar the wording.

If you hedge ("I think it was…", "maybe…"), that clue gets a **dashed border**. If nothing in the documents matches it, the agent drops it instead of holding it against the answer, because people misremember details.

### 2. A search tool for each clue

The agent has four search tools and picks one for each clue:

| Tool | Good for |
|---|---|
| **Exact words** (BM25 plus a boost for codes and names) | Form numbers, figures, product and company names |
| **Meaning** (embeddings) | Everyday wording that doesn't use the documents' terms |
| **Both lenses** (the pipeline's fused search) | The first pass over the whole question |
| **Table rows** | Rows of a data table, matched by name (e.g. "Turkey Breast" in the nutrition matrix) |

Round 1 always includes the pipeline's own search over the whole question, so the agent never starts with less than DualSight has.

### 3. The evidence check

After each round, every passage found so far is scored against every clue. A passage **backs** a clue (green) only when it:

- shares most of the clue's informative words (rare words count more than common ones),
- contains any year or code the clue names, word for word, and
- is about the thing the clue is about (the right vendor, sauce or programme).

**Partly** (amber) means some of that is missing. Two passages can back one clue together, for example a compensation table plus the rule that pays it per passenger.

This is the "how sure" meter. It fills only as clues are backed by passages. It is never the model's opinion of itself.

### 4. Search again, or stop

- **Every clue is backed:** stop and answer.
- **Some aren't:** rewrite the search for just those clues and go again. The rewrite borrows informative words from the passage that came closest, and switches tool (exact ↔ meaning). The candidate list visibly reshuffles: in the grid, ↑ and ↓ show how far each passage moved since the last round.
- **After 3 rounds** (or 12 searches), stop anyway:
  - **some clues are backed:** answer, but labelled **best guess**, naming the parts the documents don't cover;
  - **no clue is backed:** reply **"Not enough evidence"**. The model is never called, so this costs $0.

### 5. Answer from evidence only, then fact-check

The agent hands the model only the passages it chose (at most six), plus a note listing any parts that aren't covered. The model must answer in a fixed format and cite its passages. Then the same fact-checker DualSight uses recomputes every figure from those passages. A draft with a number the passages can't produce is sent back once to be rewritten.

## Reading the clue grid

Tap **"Which passage backs which clue?"** under the agent's reply:

```
Passage                          C1  C2  C3  C4  C5
✓ APPR Delay Compensation …      ██  ··  ▒▒  ▒▒  ▒▒
✓ EU261 Summary …                ··  ▒▒  ▒▒  ··  ··
✓ Checked Baggage Delay …        ··  ··  ▒▒  ··  ██
? Star Alliance Gold Baggage …   ··  ··  ▒▒  ··  ▒▒      ← left out
```

- **Columns are your clues, rows are passages.** Green: backs it. Amber: partly. Empty: no.
- **✓ rows** were used in the answer. Tap one to open the exact passage in the document.
- **? rows** were found but left out. Tap one to see why, e.g. *"Backs C5, but 'Checked Baggage Delay' backs it more strongly."*
- **A column with no green cell** is a part of your question the documents don't answer. That is exactly what the best-guess label warns about.

## Why not just use a chatbot with a big context window?

For one short document, it mostly works: the plain chatbot here reads everything and is often right. The agent earns its keep when:

- **the documents don't fit in a prompt.** The agent sends about 1,100 tokens of evidence, whatever the library's size;
- **the answer isn't in the documents.** A chatbot answers anyway; the agent flags the gap and often declines for free;
- **numbers must be right and auditable.** Every figure is recomputed, and every clue points at its passage;
- **cost per *correct* answer matters**, not just cost per answer.

The measured numbers, including the cases where the agent loses or isn't worth its cost, are in [agent-eval.md](agent-eval.md).
