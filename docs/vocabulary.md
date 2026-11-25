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

The app ships **no word list**. Everything in the review comes from a file you
import, so the repository carries no vocabulary data of its own:

```bash
.venv/bin/python scripts/import_wordlist.py --file data/vocabulary/evp-british.csv \
  --source "EVP Online" --source-ref "https://englishprofile.org"
```

`scripts/build_starter_vocabulary.py` still exists as a fallback: it harvests the
`focus` fields and lexical subtopics already authored in `data/syllabus/` and
writes `data/vocabulary/starter.csv`, so the review works with no external file
at all. That output is gitignored — running it must not quietly add a list to the
repository. It is **not** a CEFR frequency list, and every entry records
`source = catalogue-derived` so nobody can mistake it for one later. The starter
list was the original default and has been retired in favour of the imported EVP
list, which is bigger and carries a real level for each sense.

### Deployment

`./deploy.sh` copies `data/vocabulary` to the host and imports the list into the
deployed database, so a fresh deployment is usable without a manual step. The
import defaults to `--if-empty`: re-importing would replace each stored
definition with the file's (the EVP CSV has none) and erase the ones generated in
the app. Use `VOCAB_IMPORT=always ./deploy.sh` to re-import on purpose, or
`VOCAB_IMPORT=never` to leave the table alone. See `docs/deployment.md`.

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
| `--replace` | Deletes every word (all sources) and the learner progress on them, then imports this file |
| `--if-empty` | Skips the import when the table already has entries; used by the deployment |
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
sense at the easiest selected level is the one drawn, and the others stay in the
pool for later.

`--deactivate-missing` only touches rows whose `source` matches the current
import. Otherwise importing a second list would silently retire the first.

`--replace` is the opposite: it makes the database match one file by deleting
everything else, whatever its source. Use it to swap one word list for another,
not to refresh a list you are maintaining: it destroys the learner's progress on
those words, because a schedule means nothing once the word is gone. Two things
survive it:

- **Definitions already written.** The CSV usually carries no meaning column, so
  a definition on a row can only have come from an import that had one or from a
  model call the learner paid for. Those are re-applied to the matching sense
  (word, part of speech, guideword, level) instead of being thrown away.
- **Nothing else.** Back up `database/cambridge.db` first; the command prints how
  many words and progress rows it removed so the loss is never silent.

## Review model

### What a session shows

1. Words whose `due_at` has passed, oldest first. That order is the schedule and
   is the one thing a session does not randomise.
2. Then new words at the selected levels, **drawn at random**: a pool of
   candidates is sampled with `ORDER BY random()` per level and the chosen cards
   are shuffled once more before being served.

The random draw is not decoration. Ordering the candidates by `word_key` and
taking the first ten meant every session opened with the same words — all the
punctuation and digits first, then `a...` — and the learner could predict the
card list before seeing it.

Balance between levels is kept separately from randomness: the pool is sampled
per level and drawn round-robin, so selecting B1, B2 and C1 guarantees all three
appear even though the order is shuffled. Capped at 10 new words per session.

### In adaptive sessions

The review also has a step of its own inside adaptive sessions: exactly one word
per session, chosen with the same rule as the review screen (overdue first, then
new at random), so the two never disagree about what is due.

The step becomes a **gap exercise** when a sentence has already been written for
that word, and a plain **"do you know it?" card** otherwise. That split is
deliberate: writing a sentence costs a model call, and doing it while planning a
session would make the plan slow and could fail for a reason unrelated to the
session. The gap exercise counts in the session score; the card is shown as
**Sin nota** because it records the learner's own verdict, not a right or wrong
answer.

The plan does not name the word: the plan is on screen before the step is opened,
and for a gap exercise the word is the answer. See
[`docs/adaptive-sessions.md`](adaptive-sessions.md).

### Choosing levels

The levels are picked in the review screen and are **independent of the practice
level in the header**: selecting B1, B2 and C1 reviews those three in one
session. The default is the configured level alone, and changing the header level
resets the selection to it.

The selection is taken literally. `B1,B2,C1` skips A2 and C2; `B1` does not drag
A1 along. That is deliberate: a learner who asks to review B2 should not have to
sort through A1 words to find them, and the old "at or below" rule quietly did
exactly that. The selection is kept in `localStorage` on the device, so finishing
a session and starting the next one — or leaving the screen and coming back —
keeps the levels you picked. Changing the header level resets it to that level
alone, and it is never written to the profile.

The panel also says how big the selection is: each chip shows the number of words
behind its level, and the total for everything selected sits in the panel's
margin, so adding a level reports how much material it brings before any card is
served. Those numbers come from `GET /api/vocabulary/levels`, fetched once and
summed in the browser, which is why the total updates the instant a chip is
clicked instead of after another request. A level with nothing imported shows a
zero rather than vanishing from the picker.

### Two exercises: Know? and Fill the gap

The review screen has two modes, chosen with a switch at the top and remembered on
the device.

**Know?** shows the word and asks whether you know it. It is a recall prompt, and
a learner can answer it by feel.

**Fill the gap** puts the word in a sentence with a blank and offers four options:
the answer plus three wrong ones. It cannot be answered by feel, because the word
has to fit the sentence grammatically *and* mean the right thing.

The three wrong options are not three random words:

| Option | Why it is there |
| --- | --- |
| Two impossible ones | A different word class, or a meaning that makes the sentence impossible. Ruled out at a glance, so they do not turn the exercise into four guesses. |
| One trap | Same word class, grammatically fine in the gap, wrong only in meaning. This is where a learner who half-knows the word gets caught. |

The word itself is **not** in the payload until the answer is graded, because it
is the answer. Grading happens on the server: the client sends the choice and
`GET`/`POST` never expose the key first. A right answer moves the schedule as
"Knew it" and a wrong one as "Forgot", so a gap exercise and a card feed the same
spaced-repetition model rather than a parallel one.

Sentences are written by the configured model when the word's exercise is first
requested, and stored in `vocabulary_clozes` per word and difficulty — not per
learner — so a
word costs one call ever and every profile sees the same sentence. Getting an
answer wrong also fetches the meaning if none is stored, because that is the
moment the learner needs it.

#### Only one option may fit

Structure checks are not enough. A sentence can be well formed and still have two
true answers: `The apple is ___` with both `red` and `blue` offered is a broken
exercise, and the learner cannot tell it is broken. So every candidate goes
through a second pass that is shown the finished sentence and the four options and
asked which of them fit — grammar *and* meaning.

Two details make that check worth having:

- **The answer is shown in a rotated slot.** Pinned to position A, a lazy checker
  that always answers "A" looks right. Rotating by the entry id makes that reply
  wrong for three words in four.
- **The check must name the answer.** If the intended answer is not reported as
  fitting, the sentence is wrong and no option swap can save it, so the sentence is
  rewritten.

A check that cannot be read at all is treated as "unknown" and the exercise is
accepted, because a flaky second opinion should not make the mode unusable.

#### Repair instead of discard

When the answer fits but extra options do too, the sentence is usually good and
only the distractor is wrong. In that case the offending options are replaced with
new ones and the check runs again, which keeps the natural sentence the model
already wrote and costs one call instead of a full rewrite. A wholly unusable
generation is retried from scratch, `MAX_ATTEMPTS` times; after that the request
fails with `provider_error` rather than showing a broken exercise.

Residual ambiguity is possible — the check is a model judgement, not a proof.
A learner who spots a bad sentence can ask for another one from the card itself,
and the bad one is deleted so the next request writes a fresh one.

#### No waiting for the sentence

Fill the gap has to call a model for each card, so the session is written ahead of
the learner:

- As soon as the session arrives, the page asks the server to prepare the cards
  after the first one (`POST /api/vocabulary/cloze/prefetch`). The reply is
  immediate; the model works afterwards. The window keeps sliding as the learner
  advances.
- The window is most of a session (8 cards), because a window of three was
  outrun by a learner who answers quickly. Nothing is written for a word the
  session did not choose, and every sentence is cached for good, so work done for
  an abandoned session is reused rather than wasted.
- Up to three sentences are written at a time. One after another falls behind a
  learner who reads quickly; more than a handful upsets SQLite's write lock.
- The prefetch and a click on the same word share one claim, so a sentence is
  never written twice. A request that arrives while the prefetch is still writing
  waits for the stored result instead of failing, and the page retries once if
  that race is lost.

Measured against DeepSeek: the first card of a session takes 5–11 s (it is the one
that cannot be prepared in advance), and every following card answers in about
30 ms.

The words are shuffled on every request, so retrying a card does not teach "the
answer is the second button".

#### Very hard mode

The standard exercise has one real decision and two options that can be ruled out
at a glance. A learner who has seen the sentence twice can answer it by
elimination, without knowing the word.

**Muy difícil** asks for the opposite. Every wrong option is the same part of
speech as the answer and fits the gap grammatically, so none of them can be
discarded on grammar. Only close knowledge of the word settles it: a fixed
collocation, a dependent preposition, countability or transitivity, register, or
a shade of meaning (intensity, formality, positive or negative connotation) that
the sentence's own cue rules out. The prompt also asks for a sentence whose cue
carries that information — a collocation or a preposition rather than a blunt
time expression.

The second verification pass matters more here than anywhere else, because
near-synonyms are exactly what "plausible" means: if two options fit, the
exercise is broken no matter how good it looks, so the sentence is repaired or
regenerated. A rejected option is replaced with another plausible one, not with
an absurd one, so repairing does not quietly turn the card back into the
standard exercise.

Two things follow from how it is stored:

- **A separate sentence per word per difficulty.** `vocabulary_clozes` is keyed
  by `(entry_id, difficulty)`, so turning the option on costs one model call for
  that word and never overwrites the standard sentence; turning it off costs
  nothing.
- **Grading knows which one it is.** The answer request carries the difficulty,
  otherwise a hard sentence could be graded against the standard answer key.

The option is off by default, saved per device, disabled while the review is in
"¿La sabes?" mode, and shown as a `Muy difícil` badge on the card so it is clear
which exercise is on screen. Hard sentences cost one extra attempt on average
(three instead of two), because plausible options are more likely to turn out to
also fit.

#### Auto-advance after a correct answer
Answering correctly does not need a second decision, so the card can move on by
itself. A toggle in the card header (`Avance automático`) and a matching panel in
**Ajustes** control it, because the two places where a learner notices the pace
are the card and the settings screen. Both write the same device-level keys
(`cambridge:vocab-auto-advance`, `cambridge:vocab-auto-advance-delay`), read by
`services/vocabularySettings.ts`.

- **Correct answers only.** A wrong answer shows the sentence filled, the word and
  its meaning, and waits for *Siguiente palabra*; skipping that would skip the part
  worth reading.
- **The meaning is written whenever the card stays.** If auto-advance is off — or
  the answer was wrong — the card is not going anywhere, so the definition is
  requested on the spot and shown as *Escribiendo el significado…* until it
  arrives. It is stored for good, so the next time it is free. When a correct
  answer is about to advance on its own, the request is skipped: nobody would see
  the text, and it would be a paid call thrown away.
- **Delay is configurable**, 0.2–5 s in 0.1 steps, 0.5 s by default. Shorter than
  that the tick is a flash; longer and pressing the button is just as quick.
- **The timer is cancelled** by a manual advance, turning the switch off, a new
  session or leaving the page. Without that, a fire after the learner moved by hand
  would skip a word.
- **Know? is unchanged.** It is a two-button verdict, so there is nothing to
  advance from automatically.

### Three-way grading

| Answer | Effect | Accuracy |
| --- | --- | --- |
| **Knew it** | Interval grows via the shared scheduler; after 4 consecutive successes the word is `known` and leaves the queue | counts as known |
| **Forgot** | Interval resets to 1 day, `lapses += 1`, ease drops | counts as not known |
| **Not sure** | Interval 1 day, no lapse, ease drops slightly | left out |

"Not sure" exists because a two-way answer forces learners to lie. Scheduling it
soon without punishing the ease is what the answer actually means, so it is not
scored as a miss either: an earlier version counted it in the denominator, which
meant the screen promised "no penalty" while quietly marking the answer wrong.

**Accuracy is `known answers / verdicts`.** A verdict is a definite answer:
"Knew it", "Forgot" or "I already know it". It reads as *how often you said you
knew a word*, an empty figure (`—`) means nothing has been judged yet, and it is
never silently 0% just because a learner is working through new words.

The intervals come from `engines/learning/scheduler.py`, the same code that
schedules topic reviews, so "due tomorrow" cannot mean two different things in
two screens.

### Skipping

"I already know it" marks the word `known` with a 60-day interval and counts as a
known verdict, because it is the learner stating they know the word. Without it
the figure ignored every word a confident learner skipped, which is what made it
read as a broken 0%.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/vocabulary/session?levels=&limit=` | Due words plus new ones |
| POST | `/api/vocabulary/review` | `{entry_id, result}` with `known`, `forgot` or `unsure` |
| POST | `/api/vocabulary/{id}/dismiss` | Mark known without a review |
| POST | `/api/vocabulary/{id}/define` | Write the meaning of a word that has none (what "I don't know it" calls) |
| GET | `/api/vocabulary/{id}` | One word with its meaning and schedule; read-only, no model call |
| GET | `/api/vocabulary/{id}/cloze?difficulty=standard\|hard` | The fill-the-gap exercise, written on first request; each difficulty is cached separately |
| POST | `/api/vocabulary/{id}/cloze/answer` | `{choice, difficulty}`; grades it and moves the word's schedule |
| POST | `/api/vocabulary/cloze/prefetch` | `{entry_ids, difficulty}`; writes the next few sentences in the background |
| DELETE | `/api/vocabulary/{id}/cloze?difficulty=` | Throw away a bad sentence so the next request writes another, for that difficulty only |
| DELETE | `/api/vocabulary/{id}/state` | Reset a word to `new` |
| GET | `/api/vocabulary/words?level=&status=&topic=&q=` | Browse and search |
| GET | `/api/vocabulary/stats?levels=` | Counts, due total, coverage, accuracy |
| GET | `/api/vocabulary/topics` | Topic facets with counts |
| GET | `/api/vocabulary/levels` | Words available per level, always all six |

`levels` is a comma-separated list (`B1,B2,C1`) and repeats are ignored. A single
`level=` is still accepted for old callers and behaves as a one-item selection.
Serving a session never calls a model and never writes a row.

All endpoints resolve the profile from the signed cookie. Progress is per profile
and never shared.

## Data

| Table | Purpose |
| --- | --- |
| `vocabulary_entries` | Shared content: the word, its sense, level and source |
| `vocabulary_states` | Per-learner interval, ease, reps, lapses and counters |
| `vocabulary_clozes` | One gap sentence and three wrong options per word and difficulty, shared by all profiles |

`active = false` hides an entry without deleting the learner's history for it. A
cloze is deleted with its word: `ON DELETE CASCADE`.

## Meanings written by the model

Import lists often carry only the headword, so most cards arrive without a
meaning. It is written **only when the learner says they do not know the word**:
that is the one moment a model call is worth paying for, and a learner who knows
a word does not need its definition read back to them.

- Pressing **I don't know it** reveals the card. If the meaning is already stored
  it appears at once and costs nothing; if not, the card says it is being written
  and fills itself in when the answer arrives.
- The text is stored on the row, so the same word costs one call **once ever**,
  for every profile sharing this database.
- Saying "I already know it" never calls the model at all.

The text is written at the entry's own CEFR level and tagged
`definition_source = ai:<provider>/<model>`, which the card displays. A meaning
written by a model is not a dictionary entry and can be wrong, so it is never
presented as one. An imported definition is never overwritten.

Two tabs asking for the same word at once share an in-process registry, so the
second one waits for the stored answer (or is told the meaning is still being
written) instead of paying for the same definition twice.

If the provider cannot answer (`CAMBRIDGE_LLM_PROVIDER=stub`, or an API error),
the card says the meaning could not be written and the learner judges for
themselves; the review itself still works.

## Limitations

- **The EVP list has no definitions.** All 14,586 imported rows arrive with the
  headword, level, part of speech, guideword and topic only; the scraper does not
  open the per-sense *Details* panel. The meaning is written on demand instead,
  one model call per word actually reviewed, or you can import a licensed list
  that includes them.
- **Levels are the publisher's.** An EVP level is a judgement about the sense, not
  about the word in every context, and the starter list instead inherits the
  level of the topic a term came from.
- **No audio, no images, no quiz formats.** This is a flashcard loop, not a
  vocabulary exercise generator.
- **No bulk import from a live site.** By design: see the note above.
- **Cloze-in-context review is not implemented**; you recall the meaning, not the
  word in a sentence.
