# Listening and Speaking module

Phase 4 adds the two oral skills. Listening reuses the exercise engine; Speaking
is transcript-only and never invents a pronunciation score.

## Scope

Implemented:

- 10 listening tasks (two per level) in
  `data/syllabus/levels/*/listening_tasks.json`.
- 14 speaking tasks (two for A2, three per level for B1–C2) in
  `data/syllabus/levels/*/speaking_tasks.json`.
- Listening playback in the browser with a configurable play limit.
- Transcript hidden until the learner submits an attempt.
- Speaking self-recording via `MediaRecorder`, optional browser transcription,
  or a typed transcript.
- Rule-based feedback per Cambridge criterion, with statistics.
- Audio stored only with explicit consent, and deletable at any time.

Explicitly **not** implemented:

- Recorded audio files. Audio is synthesised in the browser.
- Acoustic analysis: pronunciation, stress, intonation and pausing.
- Real exam audio. All listening scripts are original text.
- Objective scoring of speaking. Bands are indicative and rule-based.

## Listening

### The part decides the format

A Cambridge listening part has a fixed shape: the part number implies one task
type, one item count and one instruction. Allowing a caller (or a model) to pick
those independently produces practice no real exam contains, so the mapping
lives in `engines/exam/listening_parts.py` and everything else asks it.

| Level | Part 1 | Part 2 | Part 3 | Part 4 | Part 5 |
| --- | --- | --- | --- | --- | --- |
| A2 | MC · 5 | Cloze · 5 | MC · 5 | MC · 5 | Matching · 5 |
| B1 | MC · 7 | MC · 6 | Cloze · 6 | MC · 6 | — |
| B2 | MC · 8 | Cloze · 10 | Matching · 5 | MC · 7 | — |
| C1 | MC · 6 | Cloze · 8 | MC · 6 | Matching · 10 | — |
| C2 | MC · 6 | Cloze · 9 | MC · 5 | Matching · 10 | — |

Rules enforced in code:

- **Unknown part** → `invalid_part`, listing the parts that do exist.
- **Wrong type for a part** (e.g. "C1 part 3 as open cloze") →
  `type_part_mismatch`, refused before the model is called.
- **Different item count** → `item_count_mismatch`.
- **A model that returns the wrong number of items** is refused, and nothing is
  published: a short task would silently score differently.
- **Matching parts** are refused with `format_not_generatable`, because this
  build cannot yet present or correct a matching grid faithfully. Refusing is
  better than shipping a task that looks like an exam but is scored differently.

The database copy of the exam structure is preferred when it exists, so a
catalogue update corrects the formats without a code change. `FALLBACK_PARTS`
serves a fresh install and catalogue validation, and a test compares the two so
they cannot drift apart. Curated tasks are validated against the same table at
import time: a wrong part or type is an error, a shortened item count is a
warning.

### Full papers

A paper is every generatable part built together, from one of two sources:

| Endpoint | Source | Script comes from |
| --- | --- | --- |
| `POST /api/listening/transcriptions/{id}/generate-paper` | A finished transcription | Your audio, transcribed locally |
| `POST /api/listening/papers/auto` | Nothing but a level | The model writes it |

`GET /api/listening/papers/parts?level=` reports which parts can be generated
and which are left out, so the UI can show the gap instead of hiding it.

Rules that apply to both:

- **The exam format is exact.** Each part keeps its own item type and item
  count; a part whose format cannot be rendered faithfully (matching) is
  reported as `SKIPPED` with a reason, never approximated.
- **Each part is independent.** A failure is reported per part and the
  successful parts are kept: one bad model answer does not throw away the rest.
- **Parts share one `paper_id`** in `generation_meta`, so a paper can be
  identified later even though each part is an ordinary exercise.
- **The transcript goes to every part request.** Without diarisation or
  per-part timing there is no faithful way to slice one continuous recording,
  so part 2 is generated from the whole text and can overlap with part 1. This
  is a real limitation, not a hidden one.

The automatic paper needs no material at all: the model writes an original
script per part and the questions about it, which are then validated exactly
like everything else. A theme ("urban transport", "a job interview") steers the
situation; the level still governs the language. Because there is no audio file,
the script is what the browser reads aloud, so those tasks behave like the
curated ones.

### Tasks from your own recordings

Three ways to add audio content:

1. **UI → "Transcribe audio" / `POST /api/listening/transcriptions`** — upload a
   recording, let local faster-whisper transcribe it, review the text and then
   generate questions. Transcription and generation are separate actions; see
   `docs/transcription.md`.
2. **UI → "Add transcript" / `POST /api/listening/custom`** — paste a transcript
   you already have and pick the exam part.
3. **`scripts/attach_audio.py`** — attach a recording to an existing task.

`GET /api/listening/parts?level=` returns the part catalogue, which the UI uses
to build the selector, so the interface cannot offer a combination the backend
would reject.

No speech-to-text ever leaves the machine: Whisper runs locally through the job
queue. When generating from a transcript that you typed or pasted, the
requirement is simply that the text exists — the model reads text, not audio.

Generated tasks use ids of the form `custom-<hex>`, appear with a *Yours* badge
and can be deleted with `DELETE /api/listening/tasks/{id}`. Deletion removes the
audio file and is refused when attempts exist, because silently rewriting past
statistics would be worse than asking the learner to keep the task.

### How listening tasks are stored

A listening task is imported as a normal exercise with `skill = LISTENING`.
The id is `curated-<task-id>` (or `custom-<hex>` for your own), which guarantees
it can never collide with a generated exercise. Items and answer keys are
rebuilt on every import, so the deterministic corrector remains the only source
of truth.

Because the task is an `Exercise`, the whole existing pipeline applies without
changes: validation, answering, deterministic correction, error bank, mastery,
statistics and the adaptive plan.

### Fields

| Field | Meaning |
| --- | --- |
| `part` | Paper part (1–4, level dependent) |
| `audio.mode` | `SYNTHESISED` in this build |
| `audio.ref` | File reference for a future real recording; `null` today |
| `audio.voice_hint` | Hint used to pick a browser voice |
| `play_limit` | Maximum plays before submission (default 2) |
| `transcript` | The script, hidden from the learner before submitting |
| `items` | Same item format as any exercise |

### Audio

Two modes coexist, decided per task:

| Mode | When | Playback |
| --- | --- | --- |
| `RECORDED` | A file exists in `data/audio/listening/` | Streamed by the backend from a tokenised URL, with `Range` support |
| `SYNTHESISED` | No file on disk | The browser reads the script with the Web Speech API |

The mode is not stored by hand: the importer resolves `audio.ref` against the
audio folder and falls back to `SYNTHESISED` with a warning when the file is
missing, so the UI can never advertise a player with nothing behind it.

Synthesised playback uses `window.speechSynthesis` at rate `0.95` and tries to
match `voice_hint`. Quality depends on the operating system and installed
voices, the rate is uniform, and the result is easier than a real recording.
Where synthesis is unavailable the script is shown instead, clearly labelled.

### Adding your own recordings

The trainer never downloads audio from third-party sites. If you own or have
licensed a recording, attach it locally:

```bash
.venv/bin/python scripts/attach_audio.py --list
.venv/bin/python scripts/attach_audio.py curated-c1-listen-lecture-01 ~/talk.mp3
.venv/bin/python scripts/attach_audio.py curated-c1-listen-lecture-01 --remove
```

The file is copied to `data/audio/listening/`, which is gitignored: licensed
material stays on your machine and never enters the repository. Allowed
extensions: mp3, m4a, aac, ogg, oga, opus, wav, webm, flac.

When a task has a recording, its script is **not** sent to the browser before
submission. With synthesised audio the script must be sent, so the transcript is
necessarily present in the client: the gating is honest for recorded tasks and
best-effort for synthesised ones.

### The play limit is enforced server-side

This is the one exam rule a browser cannot enforce alone, so it does not live in
the browser:

1. `POST /api/listening/tasks/{id}/play` registers the play in
   `listening_plays` and counts the profile's plays for that task.
2. It returns a short-lived HMAC token (5 minutes) bound to the profile and the
   task.
3. `GET /api/listening/tasks/{id}/audio` refuses to stream without a valid
   token, so knowing the URL is not enough to replay the file.
4. Past `play_limit`, the play endpoint answers `409` with
   `code: play_limit_reached`.
5. After the learner submits an attempt, the limit is lifted: the transcript is
   already visible and replaying becomes practice.

`practice=true` grants a token without consuming the allowance. The UI uses it
for the "Allow unlimited replays" checkbox, and the response sets
`enforced: false` so the client cannot pretend the limit still applies.

Because plays are rows, clearing browser storage grants nothing. This is still
not DRM: a learner who owns the file can play it outside the app.

### Transcript gating

`GET /api/listening/tasks/{id}/transcript` returns `409` until the learner has
an attempt for that exercise. Before that, `GET /api/listening/tasks/{id}`
returns the task without the transcript. This mirrors exam conditions without
pretending to be secure: the client could still reach the script in the DOM if
it were shipped, which is why it is never shipped.

## Speaking

### Flow

1. Choose a task. The preparation timer starts (`preparation_seconds`).
2. Start speaking. `MediaRecorder` records locally; if the browser exposes
   `SpeechRecognition`, a live transcript is built from it.
3. Review the transcript, set the approximate duration, decide whether to keep
   the audio and submit.
4. Read the feedback: one card per criterion, measured statistics and the
   transcript.

If the microphone is denied, the page degrades to typed input and says so. The
duration then comes from a numeric field instead of the recorder clock, so
statistics such as words per minute stay plausible.

### Criteria by level

| Level | Criteria |
| --- | --- |
| A2 | Grammar and Vocabulary, Discourse Management, Pronunciation, Interactive Communication |
| B1 | Grammar and Vocabulary, Discourse Management, Pronunciation, Interactive Communication |
| B2–C2 | Grammatical Resource, Lexical Resource, Discourse Management, Pronunciation, Interactive Communication |

The evaluator returns the criterion name declared by the task, so the card
headings always match the task definition.

### Pronunciation is never scored

`Pronunciation` is returned with `band = null`, `label = "Not assessed"` and a
comment explaining why. Stress, intonation, individual sounds and true pausing
require acoustic analysis, which this build does not do. Returning an invented
band would be worse than returning none, and the UI and the statistics endpoint
both exclude unmeasured criteria from averages.

### Statistics and formulas

| Statistic | Definition |
| --- | --- |
| Words per minute | `words / (duration_seconds / 60)` |
| Fillers | Count of `um`, `uh`, `erm`, `like`, `you know`, `I mean`, … |
| Filler ratio | Distinct filler types / words |
| Lexical diversity | Distinct words / total words |
| Discourse markers | Distinct linkers used (`because`, `although`, `however`, …) |
| Complexity markers | Subordinators and perfect/conditional forms detected |
| Tenses | Which of present, past, perfect, future appear |
| Average sentence | Mean sentence length in words |

Every band starts at 3.0, is adjusted by the rules below and is clamped to
1–5 in half-point steps.

**Grammatical Resource / Grammar and Vocabulary**

```text
+0.7 if 3 or more complexity markers, +0.3 if any, -0.5 if none
+0.4 if 4 or more tenses detected, -0.4 if 1 or fewer
+0.2 if average sentence length is 8–22 words, -0.4 if above 30
```

**Lexical Resource**

```text
threshold = 0.40 for 120+ words, else 0.50
+0.6 if diversity >= threshold + 0.08, -0.5 if diversity < threshold - 0.08
-0.8 maximum for filler types, minus 0.25 per distinct filler used
-0.5 maximum for immediate repetitions, minus 0.2 per distinct repeated word
```

**Discourse Management**

```text
+0.5 if words >= task min_words, -0.8 if below 75 % of it
-0.6 if the learner spoke for less than half the expected time
+0.5 if 3 or more discourse markers, -0.4 if none
```

**Interactive Communication** (approximation)

```text
1.0 if no measurable speech
+0.5 if the rate is 90–170 words per minute
-0.6 below 70, -0.3 above 190
-0.4 if the filler ratio exceeds 0.08
```

The overall band is the mean of the measured criteria, rounded to two decimals.
`Pronunciation` is excluded, because it has no band.

### Audio storage

- Stored only when `audio_consent` is true, under
  `database/audio/speaking/` (gitignored).
- Allowed types: `webm`, `ogg`, `wav`, `mp4`, `mpeg`. Maximum 15 MB.
- `DELETE /api/speaking/submissions/{id}` removes transcript, evaluation and
  audio. `DELETE /api/speaking/audio` removes every audio file of the profile
  and keeps the transcripts.
- Audio bytes are never returned in JSON. The stored flag is metadata only; a
  dedicated playback endpoint is not part of this phase.

## Data model

| Table | Purpose |
| --- | --- |
| `speaking_tasks` | Imported tasks, prompts, timings and criteria |
| `speaking_submissions` | Transcript, source, duration and audio metadata |
| `speaking_evaluations` | Criteria, overall, statistics and provider |
| `listening_plays` | One row per play started, used to meter the limit |
| `exercises` | Listening tasks, with `transcript`, `audio_ref`, `audio_mode`, `play_limit`, `voice_hint` |

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/listening/tasks?level=` | Listening task summaries |
| GET | `/api/listening/parts?level=` | Cambridge part catalogue: type and item count |
| GET | `/api/listening/papers/parts?level=` | Which parts can be generated for a paper |
| POST | `/api/listening/papers/auto` | Write a whole paper from a level (and an optional theme) |
| POST | `/api/listening/transcriptions/{id}/generate-paper` | Build a paper from a finished transcript |
| POST | `/api/listening/custom` | Build a task from your transcript and optional audio |
| DELETE | `/api/listening/tasks/{id}` | Delete a task you created (refused with attempts) |
| GET | `/api/listening/tasks/{id}` | Task without transcript |
| POST | `/api/listening/tasks/{id}/play` | Register a play; returns the audio token |
| GET | `/api/listening/tasks/{id}/audio?token=` | Stream recorded audio (`Range` supported) |
| GET | `/api/listening/tasks/{id}/transcript` | Script; `409` before an attempt |
| GET | `/api/speaking/tasks?level=&task_type=` | Speaking tasks |
| POST | `/api/speaking/submissions` | Multipart: transcript, duration, consent, optional audio |
| GET | `/api/speaking/submissions?level=` | History without transcripts |
| GET | `/api/speaking/submissions/{id}` | One submission with evaluation |
| DELETE | `/api/speaking/submissions/{id}` | Delete submission and its audio |
| DELETE | `/api/speaking/audio` | Delete all audio, keep transcripts |
| GET | `/api/speaking/stats?level=` | Measured criteria averages and trend |

All endpoints resolve the profile from the signed cookie.

## Limitations

- No acoustic analysis, so pronunciation, stress and intonation are unmeasured.
  Likewise, hesitation is inferred from the transcript, not from silence.
- Browser transcription quality varies a lot and is unavailable in some
  browsers; typed transcripts are the reliable fallback.
- The duration is self-reported when no recording happened, so words per minute
  can be wrong if the learner enters an unrealistic value.
- Listening audio is synthetic unless you attach a recording. It cannot assess
  the ability to understand different accents, background noise or natural
  speed.
- Generated tasks are written from your transcript, so transcription errors
  become errors in the questions. The transcript is editable for exactly this
  reason, and generation is a separate step you trigger after reviewing it.
- Matching parts (A2 part 5, B2 part 3, C1 part 4, C2 part 4) cannot be
  generated yet; the API says so instead of producing a look-alike.
- A paper sends the whole transcript to every part, so two parts can test the
  same passage. Without speaker separation it is the honest option, but it is
  not what a real recording contains.
- Automatic papers are original model writing, reviewed only by the
  deterministic validator. They are practice material, not exam-authentic
  scripts.
- The play limit is enforced per profile on the server, but it is not a security
  boundary: the learner could play their own copy of the file elsewhere.
- Bands are indicative and are not an official Cambridge mark.

## Adding real capabilities

- **Real audio:** copy a licensed file into `data/audio/listening/` and run
  `scripts/attach_audio.py`, or set `audio.ref` in the catalogue and re-import.
  The importer decides `RECORDED` only when the file resolves.
- **Acoustic scoring:** implement an evaluator with the same contract as
  `evaluate_speaking`, fill the `Pronunciation` criterion with a real band and
  set `measured = true`. The service, API and statistics need no change.
- **Stricter limits:** the play endpoint already refuses past the limit; add
  per-day quotas or a cooldown by extracting the rule from `start_play`.
