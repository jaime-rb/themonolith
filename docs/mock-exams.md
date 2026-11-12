# Mock exams

Timed, section-level simulations with a server-owned clock, deterministic marking
and a report you can compare over time.

## What a mock covers

A full Cambridge paper cannot be produced faithfully yet: matching grids, gapped
text and long reading passages are not supported by the item generator. Pretending
otherwise would be worse than saying so, so a mock is assembled from what is real:

| Source | When used |
| --- | --- |
| Curated content | A validated exercise exists for that part of that level |
| Generated exercise | The part's task type is one the generator handles |
| Excluded | Neither applies; the part is reported as skipped |

Levels do not share section labels, so the section list comes from the exam
structure: A2 and B1 use `READING`, B2–C2 use `USE_OF_ENGLISH`, and every level
has `LISTENING`. `GET /api/mock-exams/sections` reports, per part, whether it is
included and why not.

Because coverage is partial, the time limit is scaled by it:

```text
duration = official_seconds × (available_items / total_items), floor 300s
```

C1 Reading is 36 of 56 items, so a mock gets about 58 of the 90 minutes. The
report always shows both the adjusted limit and the official one.

## Timing is the server's

`POST /api/mock-exams` stores `started_at` and `expires_at`. `remaining_seconds`
is computed on every read from those timestamps, so:

- closing the tab, sleeping the laptop or changing the system clock does not
  extend the exam;
- `PATCH` refuses answers after the deadline with `time_expired`;
- reading an expired exam closes it automatically and marks it
  `status = EXPIRED` with `timed_out: true` in the report.

The UI only renders a countdown from `expires_at`; it never decides anything.

## No help during the exam

`GET /api/mock-exams/{id}` returns the items without answer keys or
explanations while the exam is in progress. Keys appear only in `results` after
submission, which is a property of the API and not of a hidden button.

## Partial progress

Answers are a JSON column on the mock and are written as the learner types
(debounced autosave). Leaving the page is not a failure state: reopening the mock
restores the saved answers and the remaining time.

## Marking and the report

Submission uses the same deterministic corrector as practice, so a mock and a
single exercise can never disagree about what is correct. Each marked item also
records an `attempt`, which keeps mastery, the error bank and the statistics
working with no extra code.

The report contains:

- overall score, percentage and an interpolated Cambridge scale score;
- per-part correct/total, score and percentage;
- the weakest part — only when something is actually below 100%;
- time limit, time used, answers given, whether it timed out;
- which parts were excluded and why;
- a per-question review with the learner's answer, the accepted answer and the
  explanation.

## Historical comparison and readiness

`GET /api/mock-exams/history` compares each mock with the most recent one at the
same level and section, and reports the best result.

`GET /api/mock-exams/readiness` blends the last three mocks (70%) with recent
practice accuracy (30%) and labels the result `likely_ready`, `borderline` or
`not_ready`, with a confidence level based on sample size.

## Limitations

- **Not a real exam.** Coverage is partial, the scale score is interpolated
  linearly within the published band instead of using Cambridge conversion
  tables, and nothing here predicts an official result.
- **Writing and Speaking are not offered.** They need a different timer and a
  review flow; the sections endpoint says so explicitly.
- **Listening parts without curated audio are excluded**, because the item
  generator writes reading exercises and filling a listening part with one would
  be a silent lie.
- **Item-level timing is not recorded**; only the total time used.
- **A snapshot is not immutable.** The plan records exercise ids, but deleting a
  generated exercise would remove its content from an old mock's review.
