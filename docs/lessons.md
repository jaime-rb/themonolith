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
