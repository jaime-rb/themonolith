# Sprint 1 acceptance

The first sprint was defined as a functional vertical slice, not a complete
product. This document maps the proposed sprint tasks to the implementation.

## Requested sprint tasks

| # | Task | Status | Where |
| --- | --- | --- | --- |
| 1 | Create repository and project structure | Done | `frontend/`, `backend/`, `data/`, `docs/`, `scripts/` |
| 2 | Configure FastAPI and React | Done | `backend/app/main.py`, `frontend/vite.config.ts` |
| 3 | Create SQLite and initial migrations | Done | `backend/alembic/versions/*_initial_schema.py` |
| 4 | Define the final content schema | Done | `data/syllabus/schema/topic.schema.json`, `docs/catalog-format.md` |
| 5 | Create an initial B1 and C1 grammar catalogue | Done | `data/syllabus/shared/`, `data/syllabus/levels/B1`, `.../C1` |
| 6 | Import the catalogue into SQLite | Done | `engines/knowledge/importer.py`, `scripts/import_catalog.py`, `POST /api/catalog/import` |
| 7 | Screen to browse topics | Done | `/practice`, `/grammar-vocabulary`, `/topics/:id` |
| 8 | First Use of English exercise | Done | 10 curated exercises, generation endpoint, practice screen |
| 9 | Save an answer and its correction | Done | `POST /api/attempts`, `services/attempts.py` |
| 10 | Show attempt history | Done | `/history`, `/progress`, dashboard recent activity |

## Acceptance criterion

> Select a topic, complete an exercise, have it corrected and save the result.

Verified manually and with automated tests:

```bash
cd backend && ../.venv/bin/pytest -q
# 452 passed across sprint 1 and phases 1.5, 2, 3, 4 and 5
```

The test `test_full_practice_cycle` generates a B1 exercise, submits wrong
answers, checks the error bank and history, subscribes the correct answers and
asserts that mastery increases.

## Additional Sprint 1 deliverables

- Adaptive recommendations filtered to content that can actually be
  practised.
- Error bank with retry links and manual resolution.
- Progress page with mastery, accuracy and next review date.
- Settings page with runtime health and idempotent catalogue re-import.
- Offline curated provider so no API key is required to demo the full loop.
- 51 catalogue topics, 35 prerequisites, 20 learning objectives, B1 and C1 exam
  structures.
- Session lifecycle and error-resolution tests.
- Frontend build and typecheck pass.

## Follow-up delivered in phase 1.5

- Local profiles without password, with signed cookie and strict data
  isolation (`docs/profiles.md`).
- Statistics and evolution screen with general metrics, per exercise type,
  comparison with the previous period, retention and error analytics
  (`docs/statistics.md`).
- Migration `5028c9e177d4` adds the profile fields and the statistics index.

## Follow-up delivered in phases 2–4

- Full A2–C2 catalogue, 50 persisted objectives, exam goal and adaptive
  sessions (`docs/adaptive-sessions.md`).
- Writing tasks with rule-based criteria feedback and version comparison
  (`docs/writing.md`).
- Listening tasks with browser-synthesised audio and a hidden transcript, and
  speaking with transcript-based criteria where pronunciation is reported as
  not assessed (`docs/listening-speaking.md`).
- Recorded listening audio served from a tokenised endpoint with `Range`
  support, and a play limit metered in the database rather than the browser.
- Optional DeepSeek provider for exercise generation, validated by the same
  rules as the curated bank (`docs/exercise-providers.md`).

## Deliberately out of scope

- Mock exams (screen marked with its future phase).
- Reading parts that require long passages and matching/gapped-text support in
  the generator.
- Authentication, multi-user accounts, PostgreSQL.
- Real LLM provider adapters (interface and prompt are ready).
- Acoustic analysis of speech, real exam audio and playback of stored audio.
- PDF import.
- Exam-day scoring conversion and official grade prediction.
