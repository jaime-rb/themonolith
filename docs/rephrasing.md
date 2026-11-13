# Rephrasing

Cambridge Use of English Part 4 asks the candidate to say the same thing another
way: a first sentence, a second sentence with a gap, and a word that must appear
inside the answer. The transformations the exam expects form a fixed, well-known
list — inversion, cleft sentences, passives with reporting verbs, conditionals,
comparatives — and this screen practises them one structure at a time.

## The catalogue is content, not code

The list of structures is **operator-supplied**. The app ships no transformation
list of its own; nothing here is hardcoded in the frontend. An operator imports
a CSV and the screen renders whatever is in the database.

```bash
.venv/bin/python scripts/import_rephrasing.py --file data/rephrasing/structures.csv
.venv/bin/python scripts/import_rephrasing.py --file list.csv --dry-run
.venv/bin/python scripts/import_rephrasing.py --file list.csv --source "my list" --replace
```

- A header row is required; column order does not matter.
- Both Spanish and English headers are accepted: `level`/`nivel`,
  `category`/`categoria`/`categoría`, `text`/`estructura`/`estructura_o_expresion`.
- `--dry-run` prints what would be imported (counts by level and category)
  without writing anything.
- `--replace` clears the table first; without it, duplicates are collapsed on
  `(level, text)`.
- Levels are validated against `A1`–`C2`; rows with an unknown level are
  reported and skipped.

The CSV the project author used is a Spanish list of Cambridge rephrasing
structures. It is not committed: exam-fidelity material that may not be
redistributed stays out of the repository, exactly like the EVP vocabulary
list. See [`docs/vocabulary.md`](vocabulary.md) for the same rule applied to
words.

## What practising a structure does

There are two ways in: **Practicar ahora** at the top of the screen, or
**Practicar** on a row of the list.

*Practicar ahora* asks the server which structure to serve
(`GET /api/rephrasing/next`). The rule is: a structure the learner has never
answered comes first, then the one that has gone untouched for longest, and the
choice is random inside each of those two groups. Randomness matters — with two
hundred unpractised structures, strict ordering would serve the same first
entries forever — but it never lets a practised structure overtake an
unpractised one. Abandoning an exercise does not count as practice: only a
submitted attempt does, so the structure stays in the queue.

The button respects the current level, category and search box, so it is a
shortcut through the filters rather than a separate mode.

Choosing **Practicar** on a structure calls `POST /api/rephrasing/generate`,
which asks the configured provider to write `N` items (default 6, maximum 10)
that all test **that one structure**. The reply is then shaped and validated:

- The **envelope is never trusted from the model**: level, skill, exercise type
  and part are decided from the request, not from the reply.
- Every item must contain the `___` gap and two sentences on separate lines. A
  single-line reply is rebuilt around the gap; an item with no gap is dropped.
- The key word is carried in the item metadata and shown as a badge, so the
  learner never has to guess which word is the constraint.
- The result goes through the same `validate_exercise` validator as every other
  generated exercise. A rejected exercise is stored with `status = REJECTED` and
  never served.

The exercise is stored as a normal `Exercise` of type
`KEY_WORD_TRANSFORMATION` with `part = 4`, attached to the grammar topics the
items actually test. This is the point of the design: correction, the error
bank, attempt history and the statistics all work through the existing path, so
a mistake made here shows up in the error bank and in mastery exactly like a
mistake made anywhere else.

## Part 4 format

Each item renders as three pieces:

```text
I have never seen such a beautiful sunset.     ← first sentence
At no time ___ such a beautiful sunset.        ← second sentence with the gap
HAVE                                           ← the word that must appear
```

The learner types only what goes in the gap. Correcting is deterministic: the
answer is normalised (case, whitespace, typographic apostrophes and trailing
punctuation are ignored) and compared against the accepted answers, never scored
by the model. All accepted variants are listed, so an inversion with either
"have I seen" or "did I see" still counts.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/rephrasing/catalogue` | Structures grouped by level and category, with counts |
| GET | `/api/rephrasing/structures?level=&category=&q=` | Filtered list for one level |
| GET | `/api/rephrasing/next?level=&category=&q=` | One structure to practise now (unpractised first, then the stalest) |
| GET | `/api/rephrasing/progress?level=` | Exercises generated per structure id |
| POST | `/api/rephrasing/generate` | Generate and validate one exercise for a structure |

Failure codes: `404` unknown structure or no match for the filters, `409` no
matching grammar topics, `503` provider unsupported, `502` provider or
validation error. `/next` needs an active profile, because "practised" is a
fact about one learner.

## Inside adaptive sessions

Adaptive sessions mix rephrasing into the plan instead of leaving it in its own
screen. A step of kind `rephrasing` carries a `structure_id` rather than a
`topic_id`, and the client calls `POST /api/rephrasing/generate` for it; a step
of kind `topic` keeps using `POST /api/exercises/generate`. Everything after
that is the same path, so a rephrasing mistake reaches the error bank and the
statistics like any other answer.

- One step every four, capped at two, and never the first or last step of a
  session: a session should open with a topic and not end on a drill.
- Structures are chosen with the same rule as the *Practicar ahora* button.
- The offline bank cannot write key word transformations, so with the `stub`
  provider the plan contains topic steps only.

## Fidelity

The transformations themselves (inversion after negative adverbials, the
third-conditional rephrase, the "it is said that" passive) are standard, but the
exact list Cambridge expects changes with the exam and the level. Treat the
imported list as a study aid, not an official syllabus, and review it against
the current handbooks before relying on it. Generated items are model-written:
the validator checks structure, not truth, so a teacher should spot-check them.
