# Multilevel catalogue and adaptive sessions

Phase 2 makes every CEFR level usable, links exercises to syllabus objectives
and turns recommendations into a runnable multi-step session.

## Catalogue content

| Level | Topics | Exam structure | Objectives | Topics with offline exercises |
| --- | --- | --- | --- | --- |
| A2 | 32 | A2 Key | 10 | 4 |
| B1 | 35 | B1 Preliminary | 10 | 6 |
| B2 | 40 | B2 First | 10 | 7 |
| C1 | 42 | C1 Advanced | 10 | 11 |
| C2 | 39 | C2 Proficiency | 10 | 5 |

87 topics in total after deduplicating shared concepts. Counts come from
`GET /api/topics?level=…`, `GET /api/catalog/objectives/…` and
`GET /api/catalog/coverage/…`.

A topic can exist at several levels with different focus (for example
`CONDITIONALS` from A2 to C2). Level files either add the level-specific depth
or define level-only topics such as `THERE_IS_THERE_ARE` (A2) or
`SUBJUNCTIVE_AND_FORMAL_STRUCTURES` (C2).

## Learning objectives

`learning_objectives.json` is imported into the `learning_objectives` table:

| Field | Purpose |
| --- | --- |
| `id` | Stable identifier, e.g. `B2-LO-01` |
| `level_code` | Level the objective belongs to |
| `statement` | What the learner should be able to do |
| `skill` | Reading, Use of English, Writing… |
| `topic_ids` | Topics that develop the objective |
| `success_criteria` | Observable evidence |

When an exercise is generated, `exercises.objective_ids` is filled from the
objectives whose `topic_ids` intersect the exercise topics at that level. The
response includes `objectives`, so the UI and future analytics can refer to the
syllabus rather than only to topic ids.

The endpoint reads from the database and falls back to the JSON file if the
table is empty.

## Practice level and exam goal

They are separate, as required by the plan:

- **Practice level** (`profiles.preferred_level`, plus the header selector)
  controls the difficulty of generated content.
- **Exam goal** (`profiles.target_exam`) records what the learner is preparing
  for. It is set from the header selector or Settings and never changes the
  content difficulty by itself.

Valid goals are the imported exam ids: `A2_KEY`, `B1_PRELIMINARY`, `B2_FIRST`,
`C1_ADVANCED`, `C2_PROFICIENCY`. An empty value means “no specific exam”.

## Adaptive session

`POST /api/sessions/adaptive` with `{level?, size}` builds and stores a plan.

### Selection

1. `recommend_topics` ranks topics: due reviews, weak mastery, new content,
   consolidation.
2. Topics are filtered to those the current provider can actually generate.
3. Each step uses the exercise format present in the bank for that topic.
4. The same bank exercise is never used twice in one session; if that would
   leave fewer steps than requested, the plan is shorter. The response reports
   the real size.

The plan is stored in `study_sessions.meta.plan` with a summary of reasons, so
it can be inspected or resumed later.

### Step lifecycle

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Planner
    participant Engine as Exercise Engine
    UI->>API: POST /sessions/adaptive {level,size}
    API->>Planner: build_plan(profile, level, bank)
    Planner-->>API: steps(topic, type, reason)
    API->>API: store session.meta.plan
    API-->>UI: session + plan
    loop each step
        UI->>Engine: POST /exercises/generate
        Engine-->>UI: validated exercise
        UI->>API: POST /attempts {session_id}
        API-->>UI: per-item correction
    end
    UI->>API: POST /sessions/{id}/finish
```

If a step cannot be generated, the learner can skip it; the session continues.
Errors still flow into the error bank and the review schedule, because
correction is unchanged.

## Content consistency

`test_content_consistency.py` enforces that, for every curated exercise, each
of its topics exists, is available at that level and declares that exercise
type. This catches the class of bug where a step is planned for a format the
provider cannot generate.

## Not included yet

- Objective-level statistics and recommendations (objectives are stored and
  exposed, but the analytics still group by topic, skill and type).
- Partial-session resume after a page reload. The plan is stored, but the UI
  starts a new session rather than restoring progress.
- Adaptive difficulty per item. Selection adapts at topic level; item
  difficulty is fixed by the generated exercise.
