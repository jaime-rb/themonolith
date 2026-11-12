# Vocabulary review

A word-level spaced-repetition trainer that runs on **your** word list. The app
ships no third-party vocabulary database, and nothing is downloaded from a
licensed source.

## Why there is no bundled word list

The English Vocabulary Profile (English Profile Online) is a Cambridge product.
Its terms allow material to be **downloaded, viewed and printed for personal,
non-commercial research and teaching**, provided no copyright notice is removed.
That permits one person to pull the list for their own study; it does **not**
permit redistribution, so nothing scraped from it is committed to this
repository. `data/vocabulary/evp-*.csv` is gitignored and a `.NOTICE.txt` is
written next to the data.

If you need a list you can ship, use one you authored or one whose licence
allows redistribution.

### Downloading the EVP list (personal use)

`scripts/scrape_evp.py` drives a real browser because the EVP site is a Bubble
single-page app: plain HTTP returns an empty shell, and the list grows by
infinite scroll.

```bash
.venv/bin/pip install playwright          # Chrome is used, no browser download
.venv/bin/python scripts/scrape_evp.py --limit 40 --headed   # smoke test
.venv/bin/python scripts/scrape_evp.py                       # full list
```

Details that matter:

- **One tab, sequential scrolls.** No parallelism, a configurable `--delay`
  (default 1.2 s) and a descriptive user agent. The site is small; there is no
  reason to hurry.
- **`Display = All` then scroll.** The list starts at 20 rows and appends as you
  scroll; the script scrolls until the count stops growing, and gives up after
  12 idle scrolls rather than looping forever.
- **Rows arrive duplicated.** The virtualised list re-renders some items, so the
  script de-duplicates on `(word, level, pos, guideword, topic)`. Rows that
  differ in any of those are genuinely different senses and are kept.
- **Definitions are not harvested.** Each sense has a *Details* panel with a
  definition and example, but that would mean one request per sense (~15,700).
  The list columns are what the page load already delivers. Definitions are
  written on demand instead, by the configured model: see [Definitions on
demand](#definitions-on-demand).
- **`--limit N`** stops early, which is how you verify parsing before committing
  to the full run.

Then import it:

```bash
.venv/bin/python scripts/import_wordlist.py --file data/vocabulary/evp-british.csv \
  --source "EVP Online" --source-ref "https://englishprofile.org"
```

Every imported row keeps `source` and `source_ref`, which is how the "do not
strip the notice" condition is honoured inside the database as well as on disk.

## Getting content in

Two scripts, both run from the repository root:

```bash
# 1. Build a starter list from this repo's own catalogue (no external data)
.venv/bin/python scripts/build_starter_vocabulary.py

# 2. Import it, or any list you are licensed to use
.venv/bin/python scripts/import_wordlist.py --file data/vocabulary/starter.csv \
  --source "catalogue-derived" --source-ref "data/syllabus"
```

`build_starter_vocabulary.py` harvests the `focus` fields and lexical subtopics
already authored in `data/syllabus/`, so the words are the ones the app already
teaches. It is **not** a CEFR frequency list, and every entry records
`source = catalogue-derived` so nobody can mistake it for one later.

### Import file format

CSV or TSV with a header row. Column order does not matter.

| Column | Required | Notes |
| --- | --- | --- |
| `word` | yes | The surface form, kept for display |
| `level` | yes | `A1`–`C2`; anything else is skipped |
| `pos` | no | `noun`, `verb`, `phrase`… |
| `guideword` | no | Disambiguates senses (`abandon STOP DOING`) |
| `topic` | no | Free text, used as a filter |
| `definition` | no | Shown when the learner reveals the card |
| `example` | no | Shown with the definition |

Useful flags:

| Flag | Effect |
| --- | --- |
| `--dry-run` | Parse and report without writing |
| `--source` | Recorded on every row; required for `--deactivate-missing` to mean anything |
| `--deactivate-missing` | Retires entries **from the same source** that are absent from this file |
| `--delimiter tab` | Overrides the automatic `.tsv` detection |

A sense is identified by `(word, pos, guideword, level)`, so `abandon` as a B2 verb
and `abandon` as C1 are two entries. Duplicates inside one file collapse to the
last occurrence, and the report says how many.

The level is part of the key because the EVP lists the same phrase at several
levels as different senses: `at least` is A2, B1 and B2, and `a bit` is A2 and
B2. Without the level in the key the import kept one row per phrase and silently
threw the others away — 43 senses in the British list, including three of `at
least`. Because a level change now reads as a new sense, moving an entry from B2
to C1 creates the C1 row and retires the B2 one rather than editing the level in
place.

A review session still shows **one card per surface form**: the card hides the
meaning, so an A2 and a B2 `at least` side by side look like a duplicate. The
sense closest to the learner's level is the one drawn, and the others stay in
the pool for later.

`--deactivate-missing` only touches rows whose `source` matches the current
import. Otherwise importing a second list would silently retire the first.

## Review model

### What a session shows

1. Words whose `due_at` has passed, oldest first.
2. Then new words at or below the chosen level, capped at 10 per session.

The level ceiling matters: a B1 learner reviewing C2 vocabulary is not learning,
they are drowning. `GET /api/vocabulary/session?level=` uses the level chosen in
the header, which is saved on the profile.

### Three-way grading

| Answer | Effect |
| --- | --- |
| **Knew it** | Interval grows via the shared scheduler; after 4 consecutive successes the word is `known` and leaves the queue |
| **Forgot** | Interval resets to 1 day, `lapses += 1`, ease drops |
| **Not sure** | Interval 1 day, no lapse, ease drops slightly |

"Not sure" exists because a two-way answer forces learners to lie. Scheduling it
soon without punishing the ease is what the answer actually means.

The intervals come from `engines/learning/scheduler.py`, the same code that
schedules topic reviews, so "due tomorrow" cannot mean two different things in
two screens.

### Skipping

"I already know it" marks the word `known` with a 60-day interval **without**
counting a review. This keeps the accuracy figure honest: a dismissed word was
never tested.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/vocabulary/session?level=&limit=` | Due words plus new ones |
| POST | `/api/vocabulary/review` | `{entry_id, result}` with `known`, `forgot` or `unsure` |
| POST | `/api/vocabulary/{id}/dismiss` | Mark known without a review |
| POST | `/api/vocabulary/{id}/define` | Write the meaning of a word that has none (the review calls it for you) |
| DELETE | `/api/vocabulary/{id}/state` | Reset a word to `new` |
| GET | `/api/vocabulary/words?level=&status=&topic=&q=` | Browse and search |
| GET | `/api/vocabulary/stats?level=` | Counts, due total, coverage, accuracy |
| GET | `/api/vocabulary/topics` | Topic facets with counts |

All endpoints resolve the profile from the signed cookie. Progress is per profile
and never shared.

## Data

| Table | Purpose |
| --- | --- |
| `vocabulary_entries` | Shared content: the word, its sense, level and source |
| `vocabulary_states` | Per-learner interval, ease, reps, lapses and counters |

`active = false` hides an entry without deleting the learner's history for it.

## Definitions written by the model

Import lists often carry only the headword, and a card whose meaning is empty
teaches nothing. Nothing is asked of the learner here: a word without a meaning
gets one written for it, and the card simply shows it when revealed.

Two things happen, so the text is usually already there by the time it is
needed:

1. **When the session is served**, the endpoint returns the cards and then, in a
   background thread, writes the meanings for every card that has none. The
   reply is not delayed by any of it.
2. **When a card appears**, the page asks for that one word directly. That covers
   the first card (the prefetch has barely started) and the case where the
   prefetch was interrupted.

Both paths share an in-process registry of words being written, so a word is
never paid for twice: whoever gets there second waits for the stored answer
instead of calling the model again.

The text is stored on the row, at the entry's own CEFR level, and tagged
`definition_source = ai:<provider>/<model>`, which the card displays. A meaning
written by a model is not a dictionary entry and can be wrong, so it is never
presented as one. An imported definition is never overwritten.

If the provider cannot answer (`CAMBRIDGE_LLM_PROVIDER=stub`, or an API error),
the card says the meaning could not be written and the learner judges for
themselves; the review itself still works.

## Limitations

- **The EVP list has no definitions.** All 14,586 imported rows arrive with the
  headword, level, part of speech, guideword and topic only; the scraper does not
  open the per-sense *Details* panel. Either write definitions on demand, or
  import a licensed list that includes them.
- **Levels are the publisher's.** An EVP level is a judgement about the sense, not
  about the word in every context, and the starter list instead inherits the
  level of the topic a term came from.
- **No audio, no images, no quiz formats.** This is a flashcard loop, not a
  vocabulary exercise generator.
- **No bulk import from a live site.** By design: see the note above.
- **Cloze-in-context review is not implemented**; you recall the meaning, not the
  word in a sentence.
