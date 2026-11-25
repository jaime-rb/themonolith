# Cambridge English Trainer

An adaptive trainer for Cambridge English exams (A2 Key to C2 Proficiency)
and for Norskprøven (Norwegian, A1 to C1).
It generates validated exercises, corrects objective answers deterministically,
explains mistakes and turns the attempt history into a learning plan.

This repository contains the **Sprint 1 vertical slice**: the complete loop

```text
catalogue → generation → validation → practice → correction → history → mastery → recommendation
```

works locally with no API key, using a manually reviewed exercise bank behind a
provider interface.

## Status

- **Backend:** FastAPI + SQLAlchemy + Alembic + SQLite. 452 tests passing.
- **Frontend:** React + TypeScript + Vite. Production build passing.
- **Languages:** Cambridge English (A2–C2) and Norwegian / Norskprøven (A1–C1),
  chosen per profile. Each language keeps its own levels, content and history.
- **Levels:** A2, B1, B2, C1 and C2 for English; A1, A2, B1, B2 and C1 for
  Norwegian, with catalogue, exam structure and objectives.
- **Content:** 87 catalogue topics, 58 prerequisite relations, 50 learning
  objectives, 21 curated exercises, 15 writing tasks, 10 listening tasks and 14
  speaking tasks, plus exam structures for all five levels.
- **Profiles:** several local learners on one device, no password, strict data
  isolation.
- **Statistics:** general and per exercise type, evolution and comparison with
  the previous period.
- **Adaptive sessions:** multi-step plans built from reviews, weaknesses and new
  content, with independent practice level and exam goal. A plan mixes three
  kinds of step — grammar topics, one rephrasing transformation and one
  vocabulary word — so a session is not all the same format.
- **Writing:** 15 exam-style tasks, editor with word limits, rule-based feedback
  per criterion with quoted evidence, version comparison and recurring patterns.
- **Listening:** exam-style tasks with browser-synthesised audio by default, and
  real recorded playback when you attach a licensed file. The play limit is
  counted server-side. You can build a task from your own recording: the exam
  part decides the task type and the number of questions.
- **Transcription:** local faster-whisper with a persistent job queue. No cloud
  speech-to-text, no API key. Transcription and question generation are separate
  actions so recognition errors can be fixed first.
- **Papers:** generate every part of a listening paper at once, either from a
  finished transcription or from nothing but a level and an optional theme.
- **Mock exams:** timed section simulations with a server-owned clock, autosaved
  progress, deterministic marking, a per-part report, history comparison and an
  indicative readiness estimate.
- **Vocabulary:** word-level spaced repetition on a list you import yourself. No
  third-party word list is bundled. It also appears as a session step, and the
  dashboard reports the accuracy of each activity instead of a tick or a cross.
- **Appearance:** light, dark or follow the system, plus six accent colours,
  saved per profile so two learners on one device can keep different themes.
  Everything is a CSS token, so no surface keeps a literal colour that would stay
  light on a dark page.
- **Lessons:** the theory each task assumes, attached to a topic and a level
  and offered from the practice screen before the exercise. Written for both
  languages, with an exam-trap block per lesson and a coverage report showing
  what is still missing.
- **Rephrasing:** practise Cambridge key word transformations (Part 4) one
  structure at a time — inversion, cleft sentences, conditionals. The structure
  list is content you import, and each exercise is validated and corrected by
  the same deterministic path as the rest of the app.
- **Speaking:** self-recording, optional browser transcription and rule-based
  feedback per criterion. Pronunciation is deliberately not scored.
- **Second language:** switch the profile to Norwegian and the app becomes a
  Norskprøven trainer: A1–C1 levels, Norwegian item prompts, and no Cambridge
  papers that the exam does not contain (Use of English, key word transformation
  and word formation are hidden rather than invented).
- **Providers:** the offline curated bank by default; an optional DeepSeek
  adapter (`deepseek-chat` or `deepseek-reasoner`) whose replies go through the
  same validator before being shown.

Not yet implemented: mock exams, authentication, PostgreSQL, PDF import and any
acoustic analysis of speech. Their screens are present and labelled with the
planned phase.

## Quick start

Requirements: Python 3.11+, Node.js 20+.

```bash
make setup            # virtualenv + backend/frontend dependencies
make migrate          # optional; the app also creates the schema on startup

# terminal 1
make backend          # http://127.0.0.1:8000  (docs at /docs)

# terminal 2
make frontend         # http://127.0.0.1:5173
```

On first startup the backend creates `database/cambridge.db`, imports the
catalogue and seeds the local user. If the JSON catalogue changes, run:

```bash
make import
# equivalent to POST /api/catalog/import
```

To reset all local data:

```bash
rm database/cambridge.db
```

The next backend start recreates and seeds the database.

### Configuration

Defaults work without a `.env`. Copy `.env.example` to `.env` to change them.

| Variable | Default | Purpose |
| --- | --- | --- |
| `CAMBRIDGE_DATABASE_URL` | `sqlite:///<repo>/database/cambridge.db` | Database URL |
| `CAMBRIDGE_LLM_PROVIDER` | `stub` | `stub`, `deepseek`, `deepseek-flash`, `deepseek-v4-pro` (and the legacy `deepseek-chat`/`deepseek-reasoner`) |
| `CAMBRIDGE_LLM_MODEL` | `curated-stub-v1` | Model label stored with exercises; ignored when the provider alias pins it |
| `CAMBRIDGE_LLM_API_KEY` | empty | Backend-only key; required by remote providers |
| `CAMBRIDGE_LLM_BASE_URL` | `https://api.deepseek.com` | Endpoint for DeepSeek or a compatible proxy |
| `CAMBRIDGE_LLM_TIMEOUT_SECONDS` | `60` | Per-request timeout |
| `CAMBRIDGE_LLM_TEMPERATURE` | `0.7` | Sampling temperature (omitted for `deepseek-reasoner`) |
| `CAMBRIDGE_LLM_MAX_TOKENS` | `2000` | Response budget |
| `CAMBRIDGE_TRANSCRIPTION_ENABLED` | `true` | Enable local speech-to-text |
| `CAMBRIDGE_TRANSCRIPTION_WORKER` | `inline` | `inline` thread or `off` for `python -m app.worker` |
| `CAMBRIDGE_WHISPER_MODEL_SIZE` | `base` | tiny, base, small, medium, large-v3 |
| `CAMBRIDGE_WHISPER_DEVICE` | `cpu` | `cpu` or `cuda` |
| `CAMBRIDGE_WHISPER_COMPUTE_TYPE` | `int8` | Precision for CTranslate2 |
| `CAMBRIDGE_AUTO_CREATE_DB` | `true` | Create tables on startup |
| `CAMBRIDGE_AUTO_SEED` | `true` | Import catalogue when the DB is empty |
| `CAMBRIDGE_SESSION_COOKIE_NAME` | `cambridge_profile` | Name of the profile cookie |
| `CAMBRIDGE_SESSION_SECRET` | generated | HMAC secret; auto-created in `database/session.secret` |
| `CAMBRIDGE_SESSION_MAX_AGE_DAYS` | `180` | Cookie lifetime |
| `CAMBRIDGE_SESSION_COOKIE_SECURE` | `false` | Set `true` behind HTTPS |
| `CAMBRIDGE_CORS_ORIGINS` | localhost Vite origins | Exact allowed browser origins |
| `CAMBRIDGE_CORS_ORIGIN_REGEX` | private LAN ranges | Origin pattern for `10/8`, `192.168/16`, `172.16/12`, `100.64/10` |
| `CAMBRIDGE_HOST` | `0.0.0.0` | API bind address; `127.0.0.1` keeps it local |
| `CAMBRIDGE_PORT` | `8000` | API port |

API keys stay in the backend. They are never sent to the browser or committed.

### Opening the app from another device

Both services bind to every interface, so a phone or tablet on the same network
can use the app:

```text
http://192.168.1.155:5173      # the address Vite prints as "Network"
```

The browser talks to Vite, which proxies `/api` server-side, so CORS is not even
involved for normal use. The API also accepts browser origins inside the private
ranges (`10/8`, `192.168/16`, `172.16/12`, `100.64/10`); public origins are still
refused, and the cookie is sent with credentials.

To keep everything on this machine instead:

```bash
make backend HOST=127.0.0.1
CAMBRIDGE_HOST=127.0.0.1 make frontend   # or set CAMBRIDGE_HOST in .env
```

When the API is exposed, startup logs a warning and `/api/health` reports
`network_exposed: true`. **Profiles are not authentication:** anyone who can
reach the app can pick any profile, and every learner's history is visible in
the profile picker. Only expose it on a network you trust; it is a household or
classroom tool, not a multi-tenant service.

### Docker deployment

A `Dockerfile` (frontend build + Nginx + FastAPI) and a `docker-compose.yml`
deploy the whole app on one host. The frontend container serves the built SPA
and proxies `/api` to the backend, so the browser uses one origin.

```bash
cp .env.docker.example .env    # first run on the target host
mkdir -p storage/{database,audio,uploads,models}
docker compose up -d --build   # http://<host>:8081
```

To deploy to `eniac@192.168.1.151`:

```bash
./deploy.sh
# or: make deploy
# or: HTTP_PORT=9000 ./deploy.sh
```

The script syncs the source with `rsync`, preserves the remote `.env` and the
SQLite/audio/Whisper volumes, backs up the database online, rebuilds the
images and waits for the healthcheck. See `docs/deployment.md` for persistence,
configuration and operations.

## Using DeepSeek

The default provider is the offline curated bank. To generate exercises with
DeepSeek instead, add three lines to `.env`:

```bash
CAMBRIDGE_LLM_PROVIDER=deepseek
CAMBRIDGE_LLM_MODEL=deepseek-chat
CAMBRIDGE_LLM_API_KEY=sk-...
```

Then restart the backend and check `GET /api/health`: it reports
`llm_provider`, `llm_model` and `llm_ready`. The Settings screen shows the same
information, including a warning badge when the key is missing.

Notes on behaviour:

- Available provider names: `deepseek` (uses `CAMBRIDGE_LLM_MODEL`),
  `deepseek-flash`, `deepseek-v4-pro`, plus the legacy `deepseek-chat` and
  `deepseek-reasoner` aliases. On the current API, `deepseek-chat` and
  `deepseek-reasoner` both resolve to `deepseek-flash`; use `deepseek-v4-pro`
  when you want the stronger model. `GET /api/health` always shows the model
  that will really be used, and each stored exercise records the model the API
  reported back.
- Every reply is parsed tolerantly (markdown fences and surrounding prose are
  stripped) and then validated by the same deterministic validator as the
  curated bank. Rejected exercises are stored with `status = REJECTED` for
  traceability and never served.
- The test suite forces `CAMBRIDGE_LLM_PROVIDER=stub` and an empty API key, so
  `make test` never calls a remote model even when a real `.env` is present.
- Each exercise records provider, model, finish reason and token usage in
  `generation_meta`, so cost and provenance can be audited later.
- Provider failures return `503` with a precise reason (`unauthorized`,
  `rate_limited`, `timeout`, `network`, `invalid_json`, `http_error`). There is
  no silent fallback to the bank: a misconfigured key is reported, not hidden.
- With a remote provider, coverage endpoints report `unrestricted: true`, so
  recommendations no longer filter topics by the size of the offline bank.

## What you can do

1. **Choose a profile** on first load. Profiles keep each learner's data
   separate and require only a name; there is no password.
2. **Set a practice level and an exam goal.** They are independent: you can
   practise B2 content while preparing C1 Advanced.
3. **Start an adaptive session** of 3–7 steps. The plan prioritises due
   reviews, then weak topics, then new content, and never repeats the same
   exercise in one session.
4. **Browse** any level's catalogue by category, search term and topic.
5. **Practise a single topic** with a generated, validated exercise.
6. **Answer** multiple-choice, open cloze, word formation or key word
   transformation items. Drafts are saved in the browser.
7. **Submit** and receive a deterministic score, the accepted answer and an
   explanation for every item.
8. **Write** a task, get an indicative band per criterion with quoted evidence,
   then revise and compare versions.
9. **Listen** to a task, answer the items and reveal the transcript only after
   submitting. Tasks with a recording use real streaming; the rest are read
   aloud by your browser. You can also build a task from your own recording:
   pick the exam part and paste the transcript.
10. **Speak** to a task, review the transcript and receive feedback per
    criterion. Pronunciation is reported as not assessed.
11. **Review** the error bank, attempt history and mastery per topic.
12. **Read your statistics**: totals, accuracy by exercise type, difficulty-
    adjusted performance, evolution with a moving average and comparison with
    the previous period.
13. **Switch levels and profiles** without losing history.
14. **Hear the verdict**: a short clip when an answer is right or wrong, in
    every screen that grades one. It plays once per submission, not once per
    item, and can be turned off in Settings. See
    [`frontend/public/sounds/NOTICE.txt`](frontend/public/sounds/NOTICE.txt) for
    the origin and licence of the two files.
15. **Review vocabulary** from an imported word list, choosing which levels to
    mix in the session, in either of two modes: **Know?** (do you know the word)
    or **Fill the gap** (pick the word for a blank among four options, two of
    them clearly wrong and one a real trap). One word also turns up inside
    adaptive sessions, as a gap exercise when a sentence exists for it and as a
    plain card otherwise. From the dashboard, read the **accuracy of each
    activity** — *3 of 8 correct, 38%* — rather than a tick or a cross per
    answer.
16. **Re-import** the JSON catalogue from the Settings screen.
17. **Practise rephrasing**: pick a level and a transformation structure (for
    example *At no time*, *Hardly… when*, *Wish*), generate a Part 4 exercise,
    complete the gaps and get a deterministic score with an explanation per
    item. The list is what you imported, so it reflects the list you are
    studying. **Practicar ahora** writes a mixed set instead: one item per
    structure, starting with the ones you have never answered and then the
    longest untouched, because six items of one transformation stop testing
    anything after the first. The structure is not named above the exercise —
    working out which transformation a sentence needs is the exercise — and each
    item reveals it with the correction. Adaptive sessions mix rephrasing steps
    into the plan too.

## Project layout

```text
.
├── backend/
│   ├── app/
│   │   ├── api/                 # FastAPI routers, deps and serialisers
│   │   ├── engines/
│   │   │   ├── knowledge/       # catalogue loader + importer
│   │   │   ├── exercise/        # generator, validator, corrector, providers
│   │   │   ├── learning/        # progress, scheduler, recommender, dashboard
│   │   │   ├── analytics/       # statistics and evolution aggregates
│   │   │   ├── writing/         # writing evaluation per criterion
│   │   │   ├── speaking/        # transcript analysis and speaking bands
│   │   │   └── exam/            # exam structure access
│   │   ├── models/              # SQLAlchemy tables
│   │   ├── schemas/             # Pydantic request/response models
│   │   ├── services/            # bootstrap, profiles, cookie, attempts…
│   │   ├── config.py
│   │   └── main.py
│   ├── alembic/                 # migrations
│   └── tests/
├── frontend/
│   ├── public/sounds/           # answer feedback clips + their licence notice
│   └── src/
│       ├── components/          # layout, profile menu and shared UI
│       ├── context/             # profile and level selection
│       ├── features/            # dashboard, topics, exercises, profiles, stats
│       ├── hooks/
│       ├── pages/
│       ├── services/api.ts
│       ├── services/sound.ts    # right/wrong clips, one per submission
│       ├── styles/global.css
│       └── types.ts
├── data/
│   ├── syllabus/
│   │   ├── norwegian/levels/{A1,A2,B1,B2,C1}/   # Norskprøven seed
│   │   ├── levels/{A2,B1,B2,C1,C2}/
│   │   ├── shared/
│   │   └── schema/topic.schema.json
│   └── examples/exercises/      # curated offline bank
├── data/audio/listening/        # your licensed recordings (gitignored)
├── database/                    # SQLite file and stored speaking audio (gitignored)
├── docs/
├── scripts/import_catalog.py
├── scripts/import_rephrasing.py # transformation list (content you supply)
├── .env.example
└── Makefile
```

## Commands

| Command | What it does |
| --- | --- |
| `make setup` | Create `.venv`, install backend and frontend dependencies |
| `make migrate` | Apply Alembic migrations |
| `make migration m="message"` | Autogenerate a new migration |
| `make backend` | Run FastAPI with reload on port 8000 |
| `make frontend` | Run Vite on port 5173 |
| `make test` | Run Pytest |
| `make typecheck` | TypeScript check |
| `make build` | Production frontend build |
| `make import` | Re-import the JSON catalogue |
| `make vocab-import` | Import `data/vocabulary/evp-british.csv` into the local database |
| `make docker-build` | Build the Docker images locally |
| `make docker-up` / `make docker-down` | Start or stop the local Compose stack |
| `make deploy` | Deploy to `eniac@192.168.1.151` (`./deploy.sh`) |

Listening audio is optional. To attach a recording you own or have licensed:

```bash
.venv/bin/python scripts/attach_audio.py --list
.venv/bin/python scripts/attach_audio.py curated-c1-listen-lecture-01 ~/talk.mp3
```

The file is copied to `data/audio/listening/`, which is gitignored. The trainer
never downloads audio from third-party sites.

## API overview

All endpoints are under `/api`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Status, provider and row counts |
| GET | `/profiles`, `/profiles/me` | Local profiles and active profile |
| POST | `/profiles`, `/profiles/{id}/select` | Create or activate a profile (sets cookie) |
| PATCH | `/profiles/{id}` | Rename, recolour, change level, archive |
| DELETE | `/profiles/{id}` | Delete profile and its data |
| POST | `/profiles/clear` | Clear the active profile |
| GET | `/stats/overview` | Totals and KPIs for the period |
| GET | `/stats/by-exercise-type` | Accuracy, adjusted accuracy, change and trend |
| GET | `/stats/by-skill`, `/stats/by-topic` | Breakdowns |
| GET | `/stats/evolution` | Bucketed series with moving average |
| GET | `/stats/errors`, `/stats/retention` | Error and retention analytics |
| GET | `/stats/compare` | Current vs previous period |
| GET | `/levels` | Levels of every language, with topic counts and their language |
| GET | `/topics?level=&category=&q=` | Filtered catalogue |
| GET | `/topics/{id}` | Topic detail, relations, objectives and progress |
| GET | `/catalog/objectives/{level}` | Persisted learning objectives |
| GET | `/catalog/coverage/{level}` | Topics with verified offline exercises |
| GET | `/exams`, `/exams/options`, `/exams/{level}` | Exam structures and compact options |
| POST | `/catalog/import` | Idempotent catalogue import |
| POST | `/exercises/generate` | Generate and validate an exercise |
| GET | `/exercises`, `/exercises/{id}` | Recent or single exercise (no answers) |
| POST | `/attempts` | Correct answers and record attempts |
| GET | `/attempts`, `/attempts/{id}` | Attempt history |
| GET | `/progress/summary?level=` | Dashboard aggregate |
| GET | `/progress/topics?level=` | Mastery by topic |
| GET | `/progress/recommendations?level=` | Adaptive suggestions |
| GET | `/errors?...` | Error bank |
| POST | `/errors/{id}/resolve` | Mark an error as resolved |
| POST/GET | `/sessions...` | Study session lifecycle |
| POST | `/sessions/adaptive` | Create a multi-step session with a stored plan |
| GET | `/writing/tasks?level=` | Writing tasks per level |
| POST | `/writing/submissions` | Evaluate and store a text |
| GET | `/writing/submissions`, `/{id}`, `/{id}/comparison` | History and version diff |
| GET | `/writing/stats`, `/writing/insights` | Per-criterion averages and recurring patterns |
| GET | `/listening/tasks?level=` | Listening tasks with play limit |
| GET | `/listening/parts?level=` | Cambridge part formats: type and item count |
| GET | `/listening/transcription/info` | Local Whisper engine and queue depth |
| POST | `/listening/transcriptions` | Upload audio and queue transcription |
| GET | `/listening/transcriptions`, `/{id}` | Queue status, progress and transcript |
| PATCH | `/listening/transcriptions/{id}` | Edit the transcript before generating |
| POST | `/listening/transcriptions/{id}/generate` | Generate questions from a ready transcript |
| POST | `/listening/transcriptions/{id}/generate-paper` | Build a whole paper from that transcript |
| GET | `/listening/papers/parts?level=` | Parts that can be generated, and those that cannot |
| POST | `/listening/papers/auto` | Write a whole paper from a level and an optional theme |
| POST | `/listening/custom` | Build a task from a transcript you paste |
| DELETE | `/listening/tasks/{id}` | Delete a task you created |
| GET | `/listening/tasks/{id}` | Task without its transcript |
| POST | `/listening/tasks/{id}/play` | Register a play; returns the audio token |
| GET | `/listening/tasks/{id}/audio?token=` | Stream recorded audio, `Range` supported |
| GET | `/listening/tasks/{id}/transcript` | Script, `409` before an attempt |
| GET | `/speaking/tasks?level=` | Speaking tasks |
| POST | `/speaking/submissions` | Multipart transcript, duration, consent, audio |
| GET | `/speaking/submissions`, `/{id}` | History and one submission |
| DELETE | `/speaking/submissions/{id}`, `/speaking/audio` | Delete one submission or all audio |
| GET | `/speaking/stats` | Measured criteria averages and trend |
| GET | `/mock-exams/sections` | Sections that can be sat, with coverage |
| POST | `/mock-exams` | Start a timed mock exam |
| GET | `/mock-exams`, `/{id}` | History and one mock (keys hidden until submitted) |
| PATCH | `/mock-exams/{id}` | Autosave answers |
| POST | `/mock-exams/{id}/submit` | Mark the exam and build the report |
| GET | `/mock-exams/history`, `/readiness` | Comparison and preparation estimate |
| GET | `/vocabulary/session?level=` | Due words plus new ones |
| POST | `/vocabulary/review` | Grade a word: known, forgot or unsure |
| GET | `/vocabulary/words`, `/stats`, `/topics` | Browse, metrics and facets |
| GET | `/rephrasing/catalogue`, `/rephrasing/structures`, `/rephrasing/progress` | Transformation structures, grouped and filtered |
| POST | `/rephrasing/mixed` | One item per structure: a varied set, most-needed structures first |
| POST | `/rephrasing/generate` | Generate a validated key word transformation exercise for one structure |
| GET | `/lessons`, `/lessons/{id}`, `/lessons/for-topic` | Lessons by level, topic or task; the lesson behind a topic |
| GET | `/lessons/coverage` | How much of a level's catalogue has a lesson |

Interactive documentation: <http://127.0.0.1:8000/docs>.

## How correctness works

- **Objective answers are always corrected by rules**, never by the LLM:
  multiple choice, open cloze, word formation and key word transformations are
  compared against validated answer keys after normalisation (case,
  whitespace, typographic apostrophes and trailing punctuation are ignored).
- **Generated exercises are validated before display.** The validator checks
  answers, options, explanations, level, topics and key-word constraints.
- **Rejected exercises are stored for traceability** but never served.
- **Attempts are append-only.** Topic progress and review dates are derived
  from attempts and can be rebuilt.
- **Writing and speaking scores are indicative**, with textual evidence, and
  never presented as an official mark. Speaking evaluates the transcript, so
  pronunciation is reported as not assessed instead of invented.

Every exercise records provider, model, prompt version, validator version,
validation issues and source. See `docs/architecture.md`.

## Content and exam fidelity

The JSON catalogue is a pedagogical structure, not an official Cambridge
syllabus. Level requirements in `shared/` are informed by common CEFR
descriptors and should be reviewed by a teacher before being treated as
authoritative.

B1 and C1 exam structures follow the published formats as closely as possible,
but **verify them against the current official handbooks** before relying on
timings or item counts. Materials must be original or properly licensed.

The offline bank is intentionally small and manually reviewed. It covers the
main pilot topics; other topics report that no verified exercise is available
until a real provider is configured.

## Roadmap

| Phase | Scope |
| --- | --- |
| 0 | Content model, data model, JSON schema, interface prototypes |
| **1 (done)** | Reading & Use of English vertical slice for B1/C1 |
| **1.5 (done)** | Local profiles without password, statistics and evolution |
| **2 (done)** | Full A2–C2 catalogue, objectives, exam goal, adaptive sessions |
| **3 (done)** | Writing editor, rule-based criteria feedback and version comparison |
| **4 (done)** | Listening with synthesised audio, speaking with transcript feedback |
| **5 (done)** | Timed mock exams, reports, history and readiness estimate |
| 6 | Quality, automation, export/import, mobile and multi-user deployment |

Sprint 1 already includes the level-aware catalogue, mastery estimation,
spaced repetition and adaptive recommendations that were originally scheduled
for Phase 2, because they are needed to prove the learning loop.

## Tests

```bash
make test
make typecheck
make build
```

Backend tests cover normalisation, validation rules, the scheduler, the full
practice cycle, generation fallback, idempotent catalogue import, profile
isolation, cookie tampering, deletion cascade, the statistics calculations,
multilevel coverage, adaptive planning, bank/catalogue consistency, writing
evaluation, listening/speaking contracts, rephrasing generation, import and
structure picking, and the DeepSeek adapter (request shape, error mapping, JSON
tolerance and rejection of invalid output).

## Documentation

- `docs/appearance.md` — themes, accents, and why every surface is a token
- `docs/lessons.md` — lessons, their block format and how a lesson reaches the
  practice screen
- `docs/languages.md` — the language dimension, level keys, what each exam
  examines and what is withheld from Norwegian
- `docs/plan.md` — consolidated development plan (v1.1): statistics/evolution
  (§20) and local profiles without password (§21)
- `docs/statistics.md` — metric definitions, formulae and known limitations
- `docs/profiles.md` — local profiles, signed cookie and isolation rules
- `docs/adaptive-sessions.md` — multilevel catalogue, objectives and session plans
- `docs/writing.md` — writing tasks, criteria, formulas and limitations
- `docs/listening-speaking.md` — listening audio, speaking flow, criteria and
  what is deliberately not measured
- `docs/transcription.md` — local faster-whisper, the job queue and its failure
  modes
- `docs/mock-exams.md` — timed mocks, coverage, marking and the readiness model
- `docs/vocabulary.md` — word review, the import format and why no list is bundled
- `docs/rephrasing.md` — key word transformations, the imported structure list and
  the Part 4 format
- `docs/catalog-format.md` — content files, overlays, validation and bank format
- `docs/exercise-providers.md` — offline bank, DeepSeek adapter, prompts and
  failure modes
- `docs/architecture.md` — engines, flows, data model and extension points
- `docs/deployment.md` — Docker Compose deployment, persistent volumes and the
  `deploy.sh` workflow
- `docs/sprint-01-acceptance.md` — sprint checklist and verified acceptance
- `data/syllabus/schema/topic.schema.json` — formal JSON Schema

## Privacy note

Profiles are a local convenience, not security. Anyone with access to this
computer — or to the network when the API is bound to `0.0.0.0` — can open any
profile from the picker. Do not use this build to store sensitive data.
Multi-user deployment requires real authentication.

## Disclaimer

This is an independent training tool. It is not affiliated with, endorsed by or
licensed by Cambridge University Press & Assessment. Cambridge English exam
names are used descriptively. Always check the current official exam
regulations and use licensed material where required.
