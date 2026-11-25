# Writing module

Writing tasks, submissions, automated evaluation and version comparison.

## Scope

Implemented:

- 15 writing tasks (three per level) imported from
  `data/syllabus/levels/*/writing_tasks.json`.
- Editor with live word count, word-limit warnings, timer and local draft.
- Deterministic, rule-based evaluation per Cambridge criterion.
- Versioned submissions: a revision creates a new row linked to the previous
  one, and the UI compares them.
- Per-criterion averages and recurring-pattern insights.

Explicitly **not** implemented:

- LLM-based evaluation. The evaluator interface is provider-ready, but the
  shipped provider is rules-based.
- Audio, handwriting, OCR or PDF submission.
- Any claim of comparison with an official Cambridge mark.

## Tasks

| Field | Meaning |
| --- | --- |
| `id` | Stable identifier, e.g. `B1-WRITE-EMAIL-01` |
| `part` | Paper part the task belongs to |
| `task_type` | `EMAIL`, `STORY`, `ARTICLE`, `ESSAY`, `LETTER`, `PROPOSAL`, `REPORT`, `REVIEW` |
| `min_words` / `max_words` | Word target from the exam format |
| `recommended_minutes` | Suggested timing |
| `criteria` | Criteria assessed (A2 uses three, B1–C2 use four) |
| `content_checks` | Required points, each with accepted wording |

A task is loaded only if it declares instructions, a valid type and a valid word
range. Unknown topic references produce a warning, not an error.

## Criteria

| Level | Criteria |
| --- | --- |
| A2 | Content, Organisation, Language |
| B1–C2 | Content, Communicative Achievement, Organisation, Language |

Each criterion receives a band from 1 to 5 in half-point steps, a label
(`Well below`, `Weak`, `Adequate`, `Good`, `Strong`), a comment and quoted
evidence from the learner's own text.

## How the bands are computed

All adjustments start from 3.0 and are clamped to 1–5.

### Content

```text
band = 3 + (matched_checks / total_checks - 0.7) * 2
band += length adjustment
```

Length adjustment: below 60% of the minimum −1.5, below 85% −0.8, below 95%
−0.3; above 110% of the maximum −0.6, above 130% −1.2.

### Communicative Achievement

- Email/letter: greeting and closing each ±0.5.
- Essay/report/proposal/review: two or more contractions −0.5, informal markers
  −0.5, an explicit stance marker +0.5.
- Story: three or more past-tense markers +0.5, one or fewer −0.5.

### Organisation

- Genre expects several paragraphs: four or more +0.5, three +0.2, two −0.3,
  one −0.8. Other genres: two or more +0.3, otherwise −0.3.
- Three or more linkers +0.7, one or two +0.2, none −0.6.
- Sentence-length standard deviation: ≥5 +0.3, ≤1.5 with four or more
  sentences −0.3.

### Language

- Lexical diversity (unique/total) compared against a length-dependent
  threshold: ±0.5–0.6.
- Flags for likely spelling slips, repeated words, lowercase `i` and missing
  capitalisation reduce the band.

Overall band = mean of the criteria. Confidence is always `low` and every
response carries a disclaimer.

## Why this is honest

- The evaluator only reports **observable features**. It cannot judge whether an
  argument is convincing, only whether required points are mentioned and whether
  structure is visible.
- No number maps to a Cambridge grade. The API returns
  `"not an official Cambridge score"` with every evaluation.
- A short, well-organised text is penalised for length, which mirrors exam
  practice but is not a judgement of writing quality.

## Data model

| Table | Purpose |
| --- | --- |
| `writing_tasks` | Imported tasks and their required points |
| `writing_submissions` | Immutable texts; `version`, `previous_id`, `root_id` |
| `writing_evaluations` | Criteria, overall, statistics, provider and version |

Submissions are append-only. A revision never mutates the previous text.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/writing/tasks?level=&part=` | Tasks for a level |
| POST | `/api/writing/submissions` | Evaluate and store a text |
| GET | `/api/writing/submissions?level=&task_id=` | History |
| GET | `/api/writing/submissions/{id}` | One submission with evaluation |
| GET | `/api/writing/submissions/{id}/comparison` | Delta vs previous version |
| GET | `/api/writing/stats?level=` | Averages per criterion and trend |
| GET | `/api/writing/insights?level=` | Recurring spelling/register features |

All endpoints resolve the profile from the signed cookie.

## Limitations

- Heuristics are language-specific and English-only.
- They reward explicit linkers and stance markers, so very literary writing may
  be under-scored.
- Content checks use keyword families, so paraphrase outside the listed
  variants can be missed.
- No grammar parser: language feedback flags surface patterns rather than
  diagnosing syntax.
- Revision comparison requires the same task, by design.

## Adding an LLM provider

Implement the same contract as `evaluate_writing` (text, task, level →
`Evaluation`), store `provider`, `model` and `criteria_version`, and keep the
deterministic evaluator available as a fallback. The service and API do not need
to change.
