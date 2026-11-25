# Lessons

A lesson is the theory a task assumes. The exercise tests it; the lesson
explains it. Without lessons the app could correct a wrong answer but gave no way
to learn the rule beforehand — a generated item on verb-second order assumed
verb-second order.

## Model

A lesson belongs to one **level** and (usually) one **topic**:

| Field | Meaning |
| --- | --- |
| `level_code` | `B1` for English, `NO:B1` for Norwegian — the same key exercises use |
| `language` | Denormalised from the level so a language filter needs no join |
| `slug` | Stable id inside the level, so a lesson URL can be readable |
| `topic_id` | The topic it explains; what links a lesson to its exercises |
| `task_type` | The task it prepares (`MULTIPLE_CHOICE`, `KEY_WORD_TRANSFORMATION`…) |
| `sections` | The body, as typed blocks rather than HTML |

The pair `(level_code, slug)` is unique, so importing the same file twice updates
in place instead of duplicating.

`topic_id` is nullable: a lesson can teach an exam technique no single topic owns
("how Part 4 is marked"). It is not nullable in the seed, because a lesson with no
topic can never be offered from a practice screen.

## Body blocks

The body is a list of blocks with a fixed set of kinds, so the renderer owns the
typography and a lesson cannot invent a layout the app has not designed:

| `kind` | Shape | Rendered as |
| --- | --- | --- |
| `paragraph` | `{text}` | prose |
| `rule` | `{items[]}` | bulleted rules, accented |
| `examples` | `{items[]}` | quoted examples in `code` |
| `table` | `{headers[], rows[][]}` | a comparison table |
| `steps` | `{steps[]}` | a numbered procedure |
| `warning` | `{text}` | an amber notice ("exam trap") |
| `tip` | `{text}` | a blue notice |

An unknown kind is **rejected at import** — not silently stored — because the
client would have nothing to draw with it.

## Where the learner meets it

- **Lecciones** (`/lessons`) lists the lessons of the active level, grouped by
  task. `/lessons?lesson=<slug>` opens one directly, which is what makes the link
  shareable and worth putting in a bookmark.
- **Práctica** calls `GET /api/lessons/for-topic?level=&topic_id=` before the
  exercise is generated and, when a lesson exists, offers *"Lee la teoría antes de
  empezar"*. A topic without a lesson simply shows nothing — that is a normal
  answer, not an error.
- **After correcting** practice started from a block, the result screen offers
  *\"Siguiente lección\"*, which opens the **theory** of the next block in the
  same level, in guide order. Reading the rule is the step before practising it,
  and the theory page ends with *\"Practicar este tema\"*. The order comes from
  `utils/guide.ts`, shared with the continuation card on `/lessons`, so both
  screens agree. The last block of a level returns to the syllabus instead of
  jumping to another level, and \"Repetir este bloque\" stays available for a low
  score.
- **A block's theory** keeps its practice button at the end of the text, after
  the explanation, not in the header. The learner reads the rule first; the
  button is the next step, not a competing call to action above the title.
- **Practice offers every format the block supports.** A chip row above the
  exercise switches between the formats the catalogue declares for the block:
  `MULTIPLE_CHOICE` and `OPEN_CLOZE` in English, plus `KEY_WORD_TRANSFORMATION`
  and `WORD_FORMATION` where the topic allows them, and `TRUE_FALSE` in
  Norwegian. Choosing one generates that exercise; the answer box appears
  instead of options, and the key word, when there is one, is shown as a badge.
  The row is hidden once the answers are corrected, because switching would
  throw the correction away.

## Formats

The list comes from the backend (`exercise_types` on the block payload), never
from the client:

- a block that maps to a catalogue topic inherits that topic's declared formats,
  in catalogue order (`PRESENT_TENSES` → multiple choice, open cloze;
  `WORD_FORMATION` → word formation first);
- a block with no topic falls back to the language's formats that need no shared
  option pool;
- with the offline bank the list is narrowed to formats the bank can serve, so a
  chip never leads to a 503.

`MATCHING` and `GAPPED_TEXT` are excluded on purpose: their items share a pool of
options or one passage, which the per-item contract of lesson practice cannot
express yet. `TRUE_FALSE` is included because each item carries its own two
options — and because leaving it out left every Norwegian block with a single
format, which hid the selector and made the practice look multiple-choice only.

The writer is told the shape of the formats whose structure the validator
enforces: a key-word prompt is three lines (original sentence, key word in
capitals, gap) and its answers are only the words that replace the gap; a
word-formation prompt carries the base word in brackets; a true/false item offers
exactly two options (the two truth values in the language of the content) and the
explanation quotes the part of the claim that decides it. The contrast rule is
limited to formats with options (`MULTIPLE_CHOICE` and `OPEN_CLOZE`): a
transformation has no distractors to contrast with.

## Contrast items

A lesson is practised through items that mostly use its structure, which invites
matching the title instead of reading the sentence. Lesson practice therefore
includes at least one **contrast item**: the keyed answer is a competing
structure, decided by an explicit cue in the sentence. Present simple practice,
for example, includes an item where *right now* makes the present continuous the
only correct answer.

The prompt requests these items and the validator checks the marker (see
`docs/exercise-providers.md`). The UI labels them only after correction, so the
learner cannot use the label to answer.

This applies to generated practice and to the curated bank: the present-tense
exercises in `data/examples/exercises/` already contain contrast items, so the
behaviour is visible with the offline provider.

## Content layout

```text
data/syllabus/levels/{A2..C2}/lessons.json          English
data/syllabus/norwegian/levels/{A1..C1}/lessons.json Norwegian
```

Each file is `{"level": ..., "version": ..., "lessons": [...]}`. The importer
reads them after the topics, so a lesson can be checked against the topic it
points at; a dangling `topic_id` is reported as a warning.

The shipped seed is deliberately small (22 lessons) and covers the tasks the app
can already generate. Coverage is reported by
`GET /api/lessons/coverage?level=` — for the seeded B1 English catalogue it is
under 10%, which is the honest number and the queue for what to write next.

## Task fidelity

Lessons describe the rules a task applies, so a learner who studied the lesson
can answer the exercise from it:

- Key word transformation lessons name the pattern the key word signals (`what` →
  `What … is/was`, `it` → `It was … that`) rather than only defining the grammar.
- Each lesson carries a **warning** block for the mistake examiners see most.
- Norwegian lessons are written in Norwegian, because the explanation is part of
  the language being learned.

The content is authored, not generated: nothing here comes from a model.

## Limitations

- 22 lessons against a catalogue of 112 topics. Coverage is reported, not hidden.
- No progress tracking per lesson (read/unread); the lesson is reference material.
- The seed's rules were written for this project and should be reviewed by a
  teacher before being treated as authoritative, like the rest of the content.
