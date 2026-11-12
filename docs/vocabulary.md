# Vocabulary review

A word-level spaced-repetition trainer that runs on **your** word list. The app
ships no third-party vocabulary database, and nothing is downloaded from a
licensed source.

## Why there is no bundled word list

The English Vocabulary Profile (English Profile Online) is a Cambridge product
and its own footer carries the copyright. Copying its 15,696 entries into this
repository would be redistribution of a licensed database, so the app provides
the *engine* and expects the *content* to come from a source you may use: an
institutional licence, an open academic list, or your own syllabus.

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

A sense is identified by `(word, pos, guideword)`, so `abandon` as a B2 verb and
`abandon` as C1 are two entries. Duplicates inside one file collapse to the last
occurrence, and the report says how many.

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

## Limitations

- **The starter list is thin and uneven.** About 170 terms harvested from a
  grammar-and-vocabulary catalogue, with definitions only where the catalogue had
  them. Many cards show "no definition was imported", which is honest but less
  useful than a real learner's dictionary.
- **Levels are approximated.** A harvested term inherits the level of the topic
  it came from, which is a proxy, not a CEFR judgement of that word.
- **No audio, no images, no quiz formats.** This is a flashcard loop, not a
  vocabulary exercise generator.
- **No bulk import from a live site.** By design: see the note above.
- **Cloze-in-context review is not implemented**; you recall the meaning, not the
  word in a sentence.
