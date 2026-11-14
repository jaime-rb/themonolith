# Languages: English and Norwegian

The trainer prepares for two exams on the same CEFR scale:

| Language | Exam family | Bands |
| --- | --- | --- |
| English (`en`) | Cambridge English | A2, B1, B2, C1, C2 |
| Norwegian (`no`) | Norskprøven | A1, A2, B1, B2, C1 |

The language is chosen **per profile**, next to the practice level and the exam
goal, and it is remembered with the profile. Switching it does not touch the
history of the other language.

## How a level is identified

A level is "one band of one language", so a level needs both halves. They are
encoded in one identifier, not two columns:

```text
English   -> "B1"        (unchanged: every stored row already uses this)
Norwegian -> "NO:B1"
```

Three decisions are behind that shape.

**English is not prefixed.** Prefixing it (`EN:B1`) would mean rewriting the
`levels` table, every `level_code` foreign key and the level lists stored inside
`topic.levels` JSON — the riskiest migration there is — for no functional gain.
New languages are prefixed, so the two can never collide.

**Keys are upper case.** About thirty call sites normalise a level with
`.upper()` (route guards, statistics filters, cache keys). With an uppercase key,
`"NO:B1".upper() == "NO:B1"`, so none of that code had to change. The language
inside a key is lowercase when read back.

**One string, not a tuple.** Every query that filters by level — recommendations,
dashboard, statistics, progress, the generator — compares a single scalar against
`topic.levels`. Keeping the level a single string left all of that untouched.

Helpers live in `backend/app/constants.py` and must be used instead of splitting
on `":"` by hand:

| Helper | Purpose |
| --- | --- |
| `level_key(language, cefr)` | Build a key |
| `level_language(key)` | Read the language (`"B1"` → `"en"`) |
| `level_cefr(key)` | Read the band (`"NO:B1"` → `"B1"`) |
| `normalise_level(value)` | Accept `no:b1`, `NO:B1` or `B1` |
| `levels_for(language)` | All keys of one language |
| `level_dir_name(key)` | Syllabus folder for a level |

`LEVEL_CODES` still exists and now contains **both** languages' keys, so the
existing `if level not in LEVEL_CODES` guards accept Norwegian without edits.

## What each language is examined on

`LANGUAGE_SKILLS` and `LANGUAGE_EXERCISE_TYPES` say what each exam actually
tests, and both the importer and the validator enforce them:

- Cambridge has a **Use of English** paper, plus open cloze, word formation and
  key word transformation.
- Norskprøven examines **reading, listening, writing and speaking**. It has no
  Use of English paper and no key word transformation.

A Norwegian topic that declares `WORD_FORMATION` is rejected at import; an
exercise that claims `USE_OF_ENGLISH` is rejected by the validator; and the
Norweigian prompt never even offers the `key_word` slot, because leaving it there
invites the model to write a task the exam does not contain.

## Content layout

```text
data/syllabus/
├── levels/{A2,B1,B2,C1,C2}/          English (unchanged)
├── shared/                            shared across English levels
├── norwegian/levels/{A1,A2,B1,B2,C1}/ Norwegian seed
└── schema/topic.schema.json
```

Level files name the band (`"level": "A1"`) rather than the internal key
(`"NO:A1"`); the loader accepts both spellings. A file in
`norwegian/levels/A1` therefore reads as `A1` while its key is `NO:A1`.

The Norwegian catalogue is a **pilot seed**: exam structure, four to five
grammar topics and one vocabulary topic per band, two objectives per band, one
writing task and one speaking task. It is enough to practise and to prove the
pipeline; the full syllabus is content to import, like the EVP word list.

## Prompts

`app/engines/exercise/llm/prompts.py` selects the item writer and the language
from the level:

- `NO:B1` → "an experienced Norskprøven item writer", Norwegian (bokmål), the
  Norwegian band list and the Norwegian formats.
- `B1` → the Cambridge writer, unchanged.

The prompt names the **band**, never the key: sending `NO:B1` invites the model
to echo an internal identifier, and it says nothing about the exam.

## Frontend

- A language switch sits in the header next to the level selector; it writes the
  new level to the profile, and the profile derives its language from the level.
- The level dropdown shows only the active language's bands, labelled by band and
  exam name (`B1 · Norskprøven`).
- The exam-goal dropdown is filtered the same way, so a Norwegian profile cannot
  be "preparing C1 Advanced".
- The brand changes with the language (`Cambridge English Trainer` /
  `Norskprøvetrener`).
- **Rephrasing is hidden and blocked** in Norwegian: the nav link disappears and
  the route renders an explanation instead, so a bookmark cannot open it either.

## Migration

`f3a7c1e90b42` is **purely additive**: it creates `languages`, adds
`levels.language` and `users.preferred_language`, and inserts the five
Norskprøven levels. No existing row, primary key or foreign key is rewritten, so
a learner's attempts cannot be damaged by it.

The models declare `level_code` as `String(16)` so a prefixed key fits. SQLite
ignores the length of `VARCHAR`, so the migration does not rebuild those tables:
a table copy to change a cosmetic length would put real attempt history at risk
for no behavioural gain. A fresh database created from the models gets the wider
declared type; a migrated one keeps `VARCHAR(2)` and behaves identically.

## What is kept per language

Everything a learner sees is scoped to the language they are studying:

| Surface | Scoped by |
| --- | --- |
| Dashboard KPIs and *Actividad reciente* | `build_dashboard` filters attempts by the level's language |
| Attempt history (`GET /api/attempts` with no level) | the profile's language |
| Lessons (`/lessons`) | `level_code`, so `B1` and `NO:B1` never mix |
| Level and exam-goal pickers | the catalogue, filtered by `language` |
| Vocabulary and rephrasing | **not yet** — see below |

The dashboard and history filters are the two that were missing: a Norwegian
profile used to see its old English attempts in both. The regression test seeds
an attempt in each language, because a test without both would pass on an empty
database and prove nothing.

## Not done yet

- **Vocabulary and rephrasing have no `language` column yet.** Both tables are
  still effectively English. Importing a Norwegian word list would currently mix
  it into the English review, so that is the next step before Norwegian
  vocabulary practice is offered.
- Listening tasks for Norwegian are not seeded; they can be generated.
- Part counts and timings in the Norskprøven structure are a pilot approximation
  and must be checked against the current HK-dir handbook before being treated as
  authoritative.
- Speaking and writing criteria for Norwegian reuse the generic CEFR criteria;
  verify them against the official assessment scales.
