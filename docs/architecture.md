# Architecture

The application separates academic content, exercise production, learning
history and exam configuration so that each can evolve independently.

```mermaid
flowchart LR
    U[Learner UI] --> API[FastAPI]
    API --> K[Knowledge Engine]
    API --> E[Exercise Engine]
    API --> L[Learning Engine]
    API --> X[Exam Engine]
    K --> DB[(SQLite)]
    E --> DB
    L --> DB
    X --> DB
    E --> P[LLM provider]
    P -. stub .-> B[Curated bank]
```

## Engines

### Knowledge Engine

`backend/app/engines/knowledge/`

- `catalog_loader.py` reads and validates JSON files in `data/syllabus`.
- `importer.py` normalises them into `topics`, `topic_relations` and
  `exam_types`.
- Content IDs are stable and immutable. Removed topics are deactivated, never
  deleted.
- Level requirements are stored as JSON so one concept can have different
  depth at A2, B1, B2, C1 and C2.

### Exercise Engine

`backend/app/engines/exercise/`

Pipeline:

1. Choose the topic and a compatible exercise type. If no explicit type is
   requested, each compatible type is tried until a provider can satisfy it.
2. Build a versioned prompt (`llm/prompts.py`).
3. Call the configured provider (`llm/`). Sprint 1 ships `stub`, which serves
   the manually reviewed bank in `data/examples/exercises`.
4. Validate structure, answers, explanations and topic references
   (`validator.py`).
5. Persist the exercise, items, answer keys and validation result **before**
   showing it to the learner.
6. Correct objective answers deterministically (`corrector.py`).

The LLM never decides whether an objective answer is correct. It only supplies
content; the validator and answer-key comparison gate everything.

Every exercise stores: provider, model, prompt version, validator version,
generation metadata, validation issues, topic IDs and source (`CURATED` or
`LLM`).

### Learning Engine

`backend/app/engines/learning/`

- `progress.py` recomputes topic progress from the append-only attempt
  history. Nothing is edited manually.
- `scheduler.py` implements a compact spaced-repetition schedule.
- `recommender.py` combines due reviews, weak topics and new content.
- `dashboard.py` aggregates totals by level and skill.
- `errors.py` powers the error bank.

`backend/app/services/adaptive.py` turns those recommendations into an ordered,
stored session plan. It filters to content the provider can generate, chooses a
format per step and avoids repeating the same exercise. See
`docs/adaptive-sessions.md`.

`backend/app/services/objectives.py` links exercises to the syllabus objectives
imported from `learning_objectives.json`.

Mastery is deliberately conservative:

```text
confidence = 1 - exp(-attempts / 4)
mastery    = accuracy * confidence + 0.5 * (1 - confidence)
```

A single lucky answer therefore does not produce high mastery. Once there are
enough observations, mastery converges on weighted accuracy.

Review intervals start at 1 day and grow through 3, 7, 16, 35 and 60 days,
scaled by ease. An error resets the interval and reduces ease.

### Exam Engine

`backend/app/engines/exam/structure.py`

- Reads `exam_types.structure`, imported from
  `data/syllabus/levels/{level}/exam_structure.json`.
- Provides section and part lookup for future mock exams.
- Sprint 1 stores full B1 Preliminary and C1 Advanced structures, but only the
  Reading & Use of English practice flow is implemented.

## Request flows

### Generate an exercise

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Gen as ExerciseGenerator
    participant Provider as LLM provider
    participant Val as Validator
    participant DB
    UI->>API: POST /api/exercises/generate
    API->>Gen: level, topic, type
    Gen->>Provider: structured request
    Provider-->>Gen: JSON exercise
    Gen->>Val: validate payload
    Val-->>Gen: valid + issues
    Gen->>DB: save exercise/items/keys
    alt valid
        Gen-->>API: exercise
        API-->>UI: 200 exercise
    else invalid
        Gen-->>API: validation error
        API-->>UI: 422 with issues
    end
```

### Submit answers

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Corrector
    participant DB
    participant Learning
    UI->>API: POST /api/attempts
    API->>Corrector: item + key + answer
    Corrector-->>API: correct, score, feedback
    API->>DB: append attempts
    API->>DB: insert errors for wrong answers
    API->>Learning: recompute topic progress
    Learning->>DB: topic_progress + review_schedule
    API-->>UI: per-item results + score
```

## Data model

| Table | Purpose |
| --- | --- |
| `levels` | A2–C2 and their associated Cambridge exams |
| `exam_types` | Exam versions and full part structures |
| `topics` | Normalised catalogue with level requirements |
| `topic_relations` | Prerequisites |
| `learning_objectives` | Syllabus objectives per level, linked by topic |
| `users` | Local profiles, preferences and archive state |
| `study_sessions` | Practice session lifecycle |
| `exercises` | Generated or curated exercises and generation metadata |
| `exercise_items` | Individual questions |
| `answer_keys` | Accepted answers, explanation, rule and criteria version |
| `attempts` | Append-only answer history |
| `errors` | Classified incorrect attempts |
| `topic_progress` | Derived mastery, accuracy and confidence |
| `review_schedule` | Due dates, interval, ease and lapses |
| `mock_exams` | Timed attempts, saved answers, plan snapshot and report |
| `writing_tasks` / `writing_submissions` / `writing_evaluations` | Writing prompts, immutable versions and criteria |
| `speaking_tasks` / `speaking_submissions` / `speaking_evaluations` | Speaking prompts, transcripts and criteria |
| `listening_plays` | Play registrations that meter the listening limit |

Mock-exam and AI-evaluation tables are deferred to later phases. The
migrations are in `backend/alembic/versions/`.

## Correction rules

| Exercise type | Rule |
| --- | --- |
| Multiple choice | Letter or option text; normalised match against the key |
| Open cloze | Normalised match against any accepted variant |
| Word formation | Normalised match against any accepted variant |
| Key word transformation | Normalised match against validated variants |
| Writing | Rule-based criteria; indicative band with quoted evidence |
| Speaking | Rule-based criteria over the transcript; pronunciation not assessed |

Normalisation ignores case, surrounding whitespace, typographic apostrophes
and trailing punctuation. Internal punctuation is preserved (`it's` ≠ `its`).

## Security and privacy

- API keys are read by the backend only (`CAMBRIDGE_LLM_API_KEY`), never
  exposed to the browser.
- The frontend talks to the backend through `/api`; Vite proxies it in
  development.
- Both services bind to `0.0.0.0` by default so the app can be opened from a
  phone on the same network. `CAMBRIDGE_HOST=127.0.0.1` keeps it local.
- CORS accepts exact origins plus the private ranges `10/8`, `192.168/16`,
  `172.16/12` and `100.64/10`, with credentials (the profile cookie needs it).
  Public origins are refused, and a preflight from one returns `400`.
- Whenever the bind address is not loopback, startup logs a warning and
  `/api/health` reports `network_exposed: true`. The profile cookie is an
  identity convenience, not authentication, so an exposed instance lets anyone
  on the network select any profile.
- Attempts and generated exercises are stored locally in SQLite.
- Speaking audio is written to `database/audio/speaking/` only when the learner
  ticks the consent box, and can be deleted at any time. Audio bytes are never
  returned in JSON.
- Data export is planned for Phase 6.

## Profiles and request scoping

Every learning endpoint depends on `get_current_profile()` (`app/api/deps.py`),
which resolves the signed `cambridge_profile` cookie. There is no hardcoded
user id. See `docs/profiles.md` for the cookie format, lifecycle and migration.

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Cookie as Signed cookie
    participant DB
    UI->>API: POST /api/profiles/123/select
    API->>DB: load profile
    API-->>UI: Set-Cookie HttpOnly (HMAC)
    UI->>API: GET /api/stats/overview
    API->>Cookie: verify signature + expiry
    API->>DB: query WHERE user_id = profile.id
    API-->>UI: statistics for that profile only
```

## Analytics Engine

`backend/app/engines/analytics/` aggregates attempts without mutating them:

- `periods.py` parses ranges and chooses day/week/month buckets.
- `service.py` builds overview, per exercise type, per skill, per topic,
  evolution, error and retention aggregates.
- Definitions and formulae are in `docs/statistics.md`.

Guarantees:

- Empty buckets are zero, never interpolated.
- Comparisons declare their sample size and return `null` changes below 10
  attempts.
- The profile always comes from the cookie.

## Mock exams

`services/mock_exams.py` assembles a section from what the build can produce,
it stores the plan as a snapshot, and it keeps the clock on the server:

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Mock as mock_exams
    participant DB
    UI->>API: POST /api/mock-exams (level, skill)
    API->>Mock: section_availability + plan
    Mock->>DB: INSERT mock (started_at, expires_at, plan)
    API-->>UI: items without answer keys
    UI->>API: PATCH /{id} (autosave answers)
    UI->>API: POST /{id}/submit
    Mock->>Mock: corrector per item + attempts
    Mock->>DB: score, scale_score, report, results
    API-->>UI: report with keys
```

Guarantees:

- Answer keys are absent from the API until the exam is graded.
- `remaining_seconds` is derived from `expires_at`, so the client cannot extend
  the exam; late saves are refused with `409`.
- Parts that cannot be produced are recorded as skipped with a reason, and the
  time limit is scaled by coverage.
- Every marked item writes an `attempt`, so mastery, the error bank and the
  statistics keep working unchanged.

See `docs/mock-exams.md`.

## Listening and Speaking
Listening does not add an engine. `catalog_loader` validates each
`listening_tasks.json` entry with the same validator used for generated
exercises, and `importer` stores it as `Exercise(id="curated-<task>")` with
`skill = LISTENING`, plus `transcript`, `audio_ref`, `audio_mode`, `play_limit`
and `voice_hint`. Consequences:

- Correction, errors, mastery, statistics and adaptive plans work unchanged.
- The transcript is withheld by `services/listening.py` until an attempt exists.
- `audio_mode` is derived, not declared: the importer resolves `audio_ref`
  against `data/audio/listening/` and falls back to `SYNTHESISED` when the file
  is missing, so the UI never offers a dead player.
- Play metering lives in `services/listening_audio.py` and the `listening_plays`
  table: a play is a row, and the audio endpoint only streams to a valid
  short-lived HMAC token bound to the profile and the task.

Speaking has its own engine (`engines/speaking/evaluator.py`) and service
(`services/speaking.py`):

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Eval as SpeakingEvaluator
    participant DB
    UI->>API: POST /api/speaking/submissions (multipart)
    API->>DB: store submission + optional audio
    API->>Eval: transcript, duration, task, level
    Eval-->>API: criteria + statistics
    API->>DB: store evaluation
    API-->>UI: bands, evidence, measured statistics
```

`Pronunciation` is always returned with `band = null` and `measured = false`,
and the statistics endpoint averages only measured criteria. See
`docs/listening-speaking.md`.

## Planned extensions from plan v1.1

Implemented: local profiles without password (plan §21), statistics
(plan §20), writing (Phase 3) and listening/speaking (Phase 4). Still open from
that plan:

- `time_spent_ms` per item and real session duration.
- `progress_snapshots` cache, only if ranges grow.
- Acoustic analysis of speaking, which is what a real pronunciation band needs.
- CSV/JSON export of statistics.

## Extending the system

- **New provider:** implement the `LLMProvider` protocol in
  `engines/exercise/llm/` and add it to `get_provider`. No other module needs to
  change. The shipped adapters are the offline curated bank and DeepSeek; see
  `docs/exercise-providers.md` for the contract, error mapping and configuration.- **New exercise type:** add it to `constants.py`, extend the validator and
  corrector, then add a template or provider instruction.
- **New level:** add JSON files under `data/syllabus/levels/` and run the
  importer.
- **New dashboard metric:** extend `engines/learning/dashboard.py`; underlying
  data stays in attempts.
