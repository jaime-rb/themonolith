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
| GET | `/api/rephrasing/progress?level=` | Exercises generated per structure id |
| POST | `/api/rephrasing/generate` | Generate and validate one exercise for a structure |

Failure codes: `404` unknown structure, `409` no matching grammar topics,
`503` provider unsupported, `502` provider or validation error.

## Fidelity

The transformations themselves (inversion after negative adverbials, the
third-conditional rephrase, the "it is said that" passive) are standard, but the
exact list Cambridge expects changes with the exam and the level. Treat the
imported list as a study aid, not an official syllabus, and review it against
the current handbooks before relying on it. Generated items are model-written:
the validator checks structure, not truth, so a teacher should spot-check them.
