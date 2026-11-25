# Statistics: definitions and formulae

Everything on the Statistics screen is derived from `attempts` joined with
`exercises` (and `errors` for the error breakdown). Nothing is stored as a
pre-computed figure, so any number can be rebuilt from history.

## Period handling

- Dates are stored in UTC and grouped in UTC.
- `from` / `to` are inclusive ISO dates (`YYYY-MM-DD`).
- Default range: the last 30 days.
- Granularity: `day`, `week` or `month`. Automatic: ≤45 days → day,
  ≤400 days → week, otherwise month. Maximum range: 1095 days.
- Empty buckets are emitted as zero for ranges up to 130 buckets. Longer ranges
  only include buckets with data. **No interpolation is ever applied.**
- Week buckets use SQLite `%Y-W%W` (weeks start on Monday).

## Core metrics

| Metric | Definition |
| --- | --- |
| `attempts` | Number of recorded answers in the period |
| `correct` | Answers marked correct by deterministic correction |
| `accuracy` | `SUM(score) / SUM(max_score)` — weighted by item value |
| `simple_accuracy` | `correct / attempts` |
| `exercises` | Distinct exercises answered |
| `active_days` | Distinct days with at least one answer |
| `streak` | Consecutive days with activity ending today (or yesterday) |
| `coverage` | Topics practised ÷ topics available at the selected level |
| `average_mastery` | Mean mastery of topics with activity (from `topic_progress`) |
| `confidence` | `low` when `attempts < 10`, otherwise `ok` |

Weighted accuracy is the primary figure because it equals the score a learner
would obtain if each item were worth its own marks. Simple accuracy is shown
only where counts matter more than marks.

## Difficulty-adjusted accuracy

Some learners practise harder content and obtain lower raw accuracy. To avoid
penalising them, each difficulty level has an expected accuracy:

| Difficulty | Expected accuracy |
| --- | --- |
| 1 | 0.90 |
| 2 | 0.80 |
| 3 | 0.65 |
| 4 | 0.50 |
| 5 | 0.40 |

For each row:

```text
expected = AVG(expected_accuracy(difficulty)) over the attempts in the row
adjusted = observed_accuracy - expected + global_accuracy
adjusted = clamp(adjusted, 0, 1)
```

`global_accuracy` is the weighted accuracy of the same filtered period. The
result answers: *relative to the expected difficulty of what I practised, do I
perform better or worse than my own average?* It is not an exam grade.

## Change against the previous period

The previous period has the same length and ends where the current one starts.

```text
absolute = current_accuracy - previous_accuracy       (percentage points)
relative = absolute / previous_accuracy
```

If either sample is below `MIN_SAMPLE` (10 attempts), `absolute` and `relative`
are reported as `null` with `confidence: "low"` and the UI shows “No comparable
period”.

## Trend inside the period

The period is split in half. Accuracy is computed for each half.

- `improving` if the second half is at least 5 percentage points higher.
- `declining` if at least 5 points lower.
- `stable` otherwise.
- `insufficient_data` if either half has fewer than 10 attempts.

## Evolution series

- One point per bucket with `attempts`, `correct` and `accuracy`.
- `moving_average` is the mean accuracy of the last up to 7 **non-empty**
  buckets, so a quiet week does not drag the line to zero.
- `null` until the first non-empty bucket.

## Retention

Retention compares the first time an **item** is answered with later answers to
the same item, within the filtered period.

- `first_attempts` / `first_accuracy`: first answer per item.
- `review_attempts` / `review_accuracy`: subsequent answers to an item already
  seen in the period.
- `reviews_due`: review-schedule entries due before the end of the period.
- `total_lapses`: sum of lapses recorded in the review schedule.

Item-level grouping is deliberate: different items of the same exercise are
different questions, not repetitions.

## Error statistics

Grouped by `errors.category` and `resolved` for the filtered period, plus the
ten topics with most errors. `resolution_rate = resolved / total`.

## Filters

Every endpoint accepts:

| Parameter | Values |
| --- | --- |
| `from`, `to` | ISO dates |
| `granularity` | `day`, `week`, `month` |
| `level` | `A2`, `B1`, `B2`, `C1`, `C2` |
| `exercise_type` | catalogue exercise types |
| `skill` | `READING`, `USE_OF_ENGLISH`, `WRITING`, `LISTENING`, `SPEAKING` |
| `difficulty` | 1–5 |

The profile is always resolved from the signed cookie. A client-supplied user id
is never accepted.

## Endpoints

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/stats/overview` | Totals, KPIs, coverage, errors |
| GET | `/api/stats/by-exercise-type` | Per type: accuracy, adjusted, change, trend |
| GET | `/api/stats/by-skill` | Per skill |
| GET | `/api/stats/by-topic` | Per topic, weakest first |
| GET | `/api/stats/evolution` | Bucketed series with moving average |
| GET | `/api/stats/errors` | Errors by category and topic |
| GET | `/api/stats/retention` | First practice vs review |
| GET | `/api/stats/compare` | Current vs previous period |

## Known limitations

- **No time per item yet.** `time_spent_ms` is planned; session duration is not
  captured, so “time practised” is not shown.
- **Writing and Speaking** are not implemented, so their statistics will appear
  once those phases exist.
- **No snapshots table.** Aggregation runs directly on `attempts`. At local
  scale this is fast; `progress_snapshots` is only worth adding if ranges become
  large. The composite index `ix_attempts_user_created` supports the queries.
- **Topic statistics explode `topic_ids` in Python**, with a 20 000-attempt
  guard per request.
- **Not an official score.** No figure here maps to a Cambridge grade.
