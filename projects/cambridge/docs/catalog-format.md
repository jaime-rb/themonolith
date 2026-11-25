# Catalogue format

The JSON files under `data/syllabus` are the academic source of truth. SQLite
stores a normalised copy that can be rebuilt at any time with:

```bash
.venv/bin/python scripts/import_catalog.py
# or: POST /api/catalog/import
```

The formal JSON Schema is `data/syllabus/schema/topic.schema.json`.

## Files

```text
data/syllabus/
├── shared/
│   ├── grammar.json        # concepts shared across levels
│   └── vocabulary.json
└── levels/
    ├── A2/grammar.json
    ├── B1/grammar.json
    ├── B1/vocabulary.json
    ├── B1/exam_structure.json
    ├── B1/learning_objectives.json
    ├── B1/writing_tasks.json
    ├── B1/listening_tasks.json
    ├── B1/speaking_tasks.json
    └── ...
```

- `shared/*.json` uses `{ "version": "1.0", "concepts": [...] }`.
- Level files use `{ "level": "B1", "version": "1.0", "topics": [...] }`,
  except the three task files, which use `{ "level": "B1", "tasks": [...] }`.
- `exam_structure.json` and `learning_objectives.json` are level-specific and
  ignored by the topic loader.
- `writing_tasks.json`, `listening_tasks.json` and `speaking_tasks.json` are
  loaded after every level, so a task can reference topics from any level.
  Listening tasks are validated as exercises and imported with
  `skill = LISTENING`; see `docs/listening-speaking.md`.
- Sprint 1 contains pilot content for B1 and C1. All five levels now have
  catalogue content; A2, B2 and C2 were completed in Phase 2.

## Shared concepts and level overlays

A shared concept is defined once and declares its focus for each level:

```json
{
  "id": "RELATIVE_CLAUSES",
  "name": "Relative Clauses",
  "description": "Defining and non-defining relative clauses.",
  "category": "GRAMMAR",
  "difficulty": 3,
  "exercise_types": ["MULTIPLE_CHOICE", "OPEN_CLOZE"],
  "prerequisites": ["WORD_ORDER"],
  "tags": ["grammar", "clauses"],
  "level_requirements": {
    "B1": ["who", "which", "that", "where"],
    "B2": ["non-defining", "whose"],
    "C1": ["reduced relatives"]
  },
  "version": "1.0"
}
```

A level file can add focus for one level without duplicating the concept:

```json
{
  "id": "RELATIVE_CLAUSES",
  "name": "Relative Clauses",
  "description": "Overlay only.",
  "category": "GRAMMAR",
  "focus": ["reduced relatives in formal prose"]
}
```

The loader applies the `focus` list to the existing shared concept for that
level. Duplicating a shared concept with a different category is an error.

## Required fields

| Field | Notes |
| --- | --- |
| `id` | Stable `UPPER_SNAKE_CASE`; never change after attempts reference it |
| `name` | Display name |
| `description` | What the topic covers |
| `category` | One of the constants in `backend/app/constants.py` |
| `difficulty` | 1–5, indicative |
| `level_requirements` | Shared concepts: at least one CEFR level |
| `exercise_types` | Compatible formats; defaults to `MULTIPLE_CHOICE` with a warning |
| `prerequisites` | Topic IDs; missing IDs produce a warning and are skipped |
| `subtopics`, `tags`, `examples` | Optional metadata |
| `version` | Record version |

Level files may use `focus` instead of `level_requirements`; the importer
converts it to `level_requirements[level]`.

## Import behaviour

- Idempotent: existing topics are updated in place.
- Topics removed from the files are **deactivated**, never deleted, so old
  attempts keep a valid reference.
- Relations are rebuilt from `prerequisites`.
- Exam structures are imported as `exam_types.structure`.
- Learning objectives are counted but kept in JSON (they are not queried yet).
- Structural errors block the import; cross-reference problems are warnings.

## Curated exercise bank

`data/examples/exercises/*.json` powers the offline LLM stub. Format:

```json
{
  "id": "curated-b1-past-perfect-001",
  "title": "Past perfect in narratives",
  "level": "B1",
  "skill": "USE_OF_ENGLISH",
  "exercise_type": "MULTIPLE_CHOICE",
  "part": 1,
  "difficulty": 2,
  "instructions": "Choose the correct option to complete each sentence.",
  "context": null,
  "topics": ["PAST_PERFECT", "PAST_TENSES"],
  "items": [
    {
      "prompt": "By the time we arrived, the film ___.",
      "options": ["had started", "has started", "started", "was starting"],
      "answer": "had started",
      "explanation": "The film started before we arrived..."
    }
  ]
}
```

Non-multiple-choice items use `answers` (all accepted variants). Key word
transformation items also require `key_word`. Every item must have an
explanation.

The generator validates every exercise before it is shown. The rules are in
`backend/app/engines/exercise/validator.py`:

- level, skill and type are known;
- topics exist in the catalogue;
- multiple-choice answers are one of the options and options are distinct;
- accepted answers are non-empty and distinct;
- explanations are present;
- key word transformation prompts contain their key word;
- word formation prompts contain a capitalised stem (warning only).

Rejected exercises are stored with `status = REJECTED` for traceability but
are never served to the learner.

## How to extend content

1. Add or edit a topic in `shared/` or the relevant level file.
2. If it needs practice, add a curated exercise to `data/examples/exercises/`
   or configure a real LLM provider.
3. Run the importer.
4. Check `GET /api/catalog/coverage/{level}` and `/api/topics?level=...`.

## Editorial note

The catalogue is a pedagogical structure, not an official Cambridge syllabus.
Exam structures follow the published formats as closely as possible, but the
files must be checked against the current official handbooks before relying on
them for exam-day timing or scoring.
