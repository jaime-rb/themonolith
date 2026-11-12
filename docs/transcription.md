# Transcription

Local speech-to-text with **faster-whisper**. No cloud model, no API key, no
audio leaving the machine.

## Why a queue

Transcribing 30 seconds on CPU takes a few seconds; a 40-minute lecture takes
minutes. Doing that inside an HTTP request would block a worker and time out, so
the work is queued:

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Queue as transcription_jobs
    participant Worker
    participant Whisper
    UI->>API: POST /listening/transcriptions (audio)
    API->>Queue: INSERT status=PENDING
    API-->>UI: 201 job
    Worker->>Queue: claim oldest PENDING (atomic)
    Worker->>Whisper: transcribe(file)
    Whisper-->>Worker: text + segments
    Worker->>Queue: status=READY, transcript, segments
    UI->>API: GET /listening/transcriptions/{id} (poll)
    UI->>API: POST .../{id}/generate (separate action)
```

Transcription and question generation are **separate actions** on purpose: a
recognition error ("what health was meeting my neighbour" instead of "what
helped") would otherwise become a wrong answer key. The learner reviews and can
edit the text first.

## Running the worker

| Mode | Configuration | Use |
| --- | --- | --- |
| Inline | `CAMBRIDGE_TRANSCRIPTION_WORKER=inline` (default) | A daemon thread inside the API. Simplest for one user. |
| Standalone | `CAMBRIDGE_TRANSCRIPTION_WORKER=off` + `python -m app.worker` | Keeps the CPU-heavy model out of the web process; allows several workers. |
| Disabled | `CAMBRIDGE_TRANSCRIPTION_ENABLED=false` | Uploads are refused with `transcription_disabled`. |

```bash
# process the pending queue and exit
.venv/bin/python -m app.worker --once

# keep working, with a bigger model
.venv/bin/python -m app.worker --model small --warm-up
```

`run_forever` requeues jobs left in `RUNNING` by a crashed process, so a
restart does not strand work.

## Claiming jobs safely

`claim_next` selects the oldest `PENDING` id, then updates it with
`WHERE status='PENDING'` and requires exactly one affected row. If two workers
race, the loser sees `rowcount == 0`, rolls back and retries. No lock table and
no broker are needed: SQLite serialises the write.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `CAMBRIDGE_TRANSCRIPTION_ENABLED` | `true` | Master switch |
| `CAMBRIDGE_TRANSCRIPTION_WORKER` | `inline` | `inline`, `off` |
| `CAMBRIDGE_WHISPER_MODEL_SIZE` | `base` | `tiny`, `base`, `small`, `medium`, `large-v3` |
| `CAMBRIDGE_WHISPER_DEVICE` | `cpu` | `cpu` or `cuda` |
| `CAMBRIDGE_WHISPER_COMPUTE_TYPE` | `int8` | `int8`, `float16`, `float32` |
| `CAMBRIDGE_WHISPER_BEAM_SIZE` | `5` | Higher is slower and slightly better |
| `CAMBRIDGE_WHISPER_LANGUAGE` | unset | Pin a language; unset detects it |
| `CAMBRIDGE_WHISPER_DOWNLOAD_ROOT` | unset | Where weights are cached |

Measured on this machine (12 cores, CPU, `int8`): 33 seconds of speech
transcribed in **4.1 seconds** with `base`. The model loads in under a second
once cached.

`PyAV` is capped below 19 in `requirements.txt`: version 19 removed the
`metadata_errors` argument that faster-whisper still passes, which fails with
`TypeError: open() got an unexpected keyword argument 'metadata_errors'`.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/listening/transcription/info` | Engine, model, size limits, queue depth |
| POST | `/api/listening/transcriptions` | Upload audio and queue it |
| GET | `/api/listening/transcriptions` | Recent jobs for the profile |
| GET | `/api/listening/transcriptions/{id}` | Status, progress, transcript, segments |
| PATCH | `/api/listening/transcriptions/{id}` | Edit the transcript (marks it as edited) |
| POST | `/api/listening/transcriptions/{id}/retry` | Requeue a failed job |
| DELETE | `/api/listening/transcriptions/{id}` | Delete the job and its audio |
| POST | `/api/listening/transcriptions/{id}/generate` | Turn a ready transcript into questions |

Statuses: `PENDING → RUNNING → READY` or `FAILED` (retryable) / `CANCELLED`.
Progress is written from the transcription callback, so the UI can show a bar.

`ready_for_generation` is `true` only when the job is `READY` **and** the
transcript has at least 80 words, which is the minimum the generator accepts.

## Data

| Table | Purpose |
| --- | --- |
| `transcription_jobs` | Queue row, transcript, segments, timings and errors |

Audio files live in `data/audio/listening/` (gitignored) with a
`transcript-<hex>` prefix, so they are never confused with catalogue content.
Deleting a job removes its file. Generating questions **reuses** that file as
the task audio, so the learner never uploads it twice.

## Failure modes

| Situation | Behaviour |
| --- | --- |
| `faster-whisper` not installed | `engine_missing`, 503 |
| Model cannot be loaded or downloaded | `model_unavailable` with the cause |
| No speech detected (music, silence) | `empty_transcript`, job `FAILED` |
| Corrupt or unsupported codec | `transcription_failed` with the exception type |
| Upload too large | `audio_too_large` (100 MB) |
| Empty upload | `empty_upload` |
| Wrong extension | `unsupported_audio` |

A failed job keeps its audio and its error, so retrying needs no re-upload.
One failing file never stops the worker: exceptions are caught per job.

## Limitations

- **CPU only by default.** No GPU is assumed; `float16` on `cuda` would be much
  faster when available.
- **Accuracy varies.** On the test sample the recogniser wrote "what health was
  meeting my neighbour" for "what helped was meeting my neighbour", and turned
  "forty" into "40". That is exactly why the transcript is editable and
  generation is a separate step.
- **No diarisation.** Speaker labels are not produced, so "who said what" items
  cannot be generated automatically.
- **No timestamps per word.** Segments have start/end, not word-level timing.
- **Model weights download once.** The first run needs network access; after
  that the machine can stay offline.
- **Not secure multi-tenancy.** Jobs are scoped to the profile cookie, like the
  rest of the app, which is a local convenience and not authentication.
