# Exercise providers

The exercise engine never talks to a model directly. It asks an `LLMProvider`
for a structured payload, validates it deterministically and only then serves
it. Two providers ship today: the offline curated bank and DeepSeek.

## The contract

`backend/app/engines/exercise/llm/base.py`

```python
@dataclass
class GenerationRequest:
    level: str
    topic_id: str | None
    topic_name: str | None
    exercise_type: str
    difficulty: int | None = None
    part: int | None = None
    # Practice started from a lesson: the block's name and its subtopics.
    block_label: str | None = None
    focus: list[str] = field(default_factory=list)

class LLMProvider(Protocol):
    name: str
    model: str
    def generate_exercise(self, request: GenerationRequest) -> GeneratedExercise: ...
```

`GeneratedExercise` carries the payload plus `provider`, `model` and a `meta`
dict. `meta` is stored in `exercises.generation_meta`, next to the request, the
prompt excerpt and the validation report.

Failures are reported by raising `ExerciseGenerationUnavailable`. The generator
uses it to try the next compatible exercise type, and the API turns it into a
`503` with a machine-readable `reason`.

## Contrast items

A lesson teaches one structure (present simple, inversion, `used to`). If every
item uses that structure, the learner can answer by matching the title instead
of reading the sentence. Lesson practice therefore asks for **contrast items**:
items whose keyed answer is a *competing* structure, with the deciding cue in
the sentence (`right now`, `these days`, a stative verb, a temporary situation).

Each item carries two optional fields:

| Field | Meaning |
| --- | --- |
| `tests_contrast` | `true` when the keyed answer is not the focus structure |
| `contrast_with` | The competing structure that is correct (`present continuous`) |

The prompt sets these only for lesson practice (`block_label` present); reading
and vocabulary exercises are unchanged. `validate_exercise` enforces what it can
deterministically, without judging the linguistics:

- `missing_contrast_with` is an **error** when the item is marked as a contrast
  but names no competing structure.
- `contrast_not_explained` is a **warning** when the explanation never mentions
  the named structure.
- `no_contrast_item` is a **warning** when lesson practice contains no contrast
  item at all. It is deliberately not an error: rejecting the exercise would
  leave the learner with nothing to practise when a model ignores the rule.

Both fields are stored in the item's `metadata` and reach the client, which
shows the marker **only after correction**. Announcing it in the prompt would
hand over the answer.

The offline bank has contrast items too, so the behaviour is visible without a
key: `data/examples/exercises/a2_present_tense_contrast_mc.json` and
`b1_present_tense_contrast_mc.json` cover `PRESENT_TENSES`.

## Providers

| `CAMBRIDGE_LLM_PROVIDER` | Adapter | Needs a key | Notes |
| --- | --- | --- | --- |
| `stub` (default) | `StubLLMProvider` | No | Serves `data/examples/exercises`. Fully offline. |
| `curated` / `curated-stub-v1` | `StubLLMProvider` | No | Aliases of `stub`. |
| `deepseek` | `DeepSeekProvider` | Yes | Uses `CAMBRIDGE_LLM_MODEL`, or `deepseek-chat` if unset. |
| `deepseek-flash` | `DeepSeekProvider` | Yes | Pins `deepseek-flash`. |
| `deepseek-v4-pro` | `DeepSeekProvider` | Yes | Pins `deepseek-v4-pro`. |
| `deepseek-chat` | `DeepSeekProvider` | Yes | Legacy alias; the current API resolves it to `deepseek-flash`. |
| `deepseek-reasoner` | `DeepSeekProvider` | Yes | Legacy alias; also resolves to `deepseek-flash` today. |

The ids actually available to an account can be listed with:

```bash
curl https://api.deepseek.com/models -H "Authorization: Bearer $CAMBRIDGE_LLM_API_KEY"
```

At the time of writing that call returns `deepseek-flash` (DeepSeek-V4.1-Flash)
and `deepseek-v4-pro` (DeepSeek-V4-Pro), both with a 1M-token context window.
`deepseek-chat` and `deepseek-reasoner` are accepted but map to
`deepseek-flash`. Because names drift, `/api/health` reports the resolved model
and every stored exercise keeps the model the API reported in
`generation_meta.response_model`, next to `generation_meta.requested_model`.

`is_stub_provider()` in `engines/exercise/llm/__init__.py` is the single source
of truth for "this provider uses the local bank". Coverage endpoints, adaptive
planning and recommendations use it to decide whether to filter by bank size.

## DeepSeek

### Configuration

```bash
CAMBRIDGE_LLM_PROVIDER=deepseek
CAMBRIDGE_LLM_MODEL=deepseek-chat
CAMBRIDGE_LLM_API_KEY=sk-...
# optional
CAMBRIDGE_LLM_BASE_URL=https://api.deepseek.com
CAMBRIDGE_LLM_TIMEOUT_SECONDS=60
CAMBRIDGE_LLM_TEMPERATURE=0.7
CAMBRIDGE_LLM_MAX_TOKENS=2000
```

The key is read by the backend only. It is never serialised into a response,
logged or sent to the browser.

### Request

`POST {base_url}/chat/completions` with a system message and the versioned
prompt from `engines/exercise/llm/prompts.py`:

```json
{
  "model": "deepseek-chat",
  "messages": [
    { "role": "system", "content": "You are an experienced Cambridge English item writer. ..." },
    { "role": "user", "content": "<build_prompt(request)>" }
  ],
  "max_tokens": 2000,
  "temperature": 0.7,
  "stream": false,
  "response_format": { "type": "json_object" }
}
```

`response_format` and `temperature` are omitted for `deepseek-reasoner`, which
rejects JSON mode.

### Response handling

1. **HTTP status** is mapped to a reason before anything else.
2. **Body** must be JSON with at least one choice and a message object.
3. **Content** is parsed tolerantly: markdown fences are stripped, and if the
   reply wraps the object in prose the first `{` to the last `}` is retried.
4. **The payload is not trusted.** `validate_exercise` checks level, type,
   options, answers, explanations and topic ids exactly as it does for the
   curated bank. A rejected exercise is stored with `status = REJECTED` and the
   API returns `422` with the issue list.

`meta` records `provider_endpoint`, `requested_model`, `response_model`,
`finish_reason`, `usage` and, for reasoning models, `reasoning_characters`.

### Failure modes

| `reason` | Cause | What the learner sees |
| --- | --- | --- |
| `api_key` (at startup of a request) | `CAMBRIDGE_LLM_API_KEY` missing | 503 naming the variable |
| `unauthorized` | HTTP 401/403 | 503 asking to check the key |
| `rate_limited` | HTTP 429 | 503 asking to retry later |
| `http_error` | Any other 4xx/5xx | 503 with status and body excerpt |
| `timeout` | Request exceeded `CAMBRIDGE_LLM_TIMEOUT_SECONDS` | 503 with the limit |
| `network` | DNS, TLS or connection failure | 503 |
| `invalid_response` | Non-JSON body | 503 |
| `empty_completion` | No choices or no message | 503 |
| `invalid_json` | Content is not a JSON object | 503 |

There is **no automatic fallback** to the curated bank. A misconfigured key or
an outage is reported instead of being silently replaced by different content.
If a fallback is wanted later, wrap two providers in a decorator; the generator
and the API need no changes.

### Cost and rate limits

Each successful generation consumes one DeepSeek call. Token usage is stored
with the exercise, so cost can be reconstructed from the database. Generation
is per request, not batched, and there is no cache; adaptive sessions can
trigger several calls in a row.

## Health and observability

`GET /api/health` reports `llm_provider`, `llm_model` (already resolved, so a
bare `deepseek` shows `deepseek-chat`) and `llm_ready` (`llm_ready` is `true`
for the stub, and for remote providers only when a key is present). The
Settings screen renders the same values with a warning badge when the key is
missing.

Every stored exercise keeps `provider`, `model`, `prompt_version`,
`validator_version`, `validation` and `generation_meta`, so a session can be
audited without re-running the model.

## Tests never call the network

`backend/tests/conftest.py` forces `CAMBRIDGE_LLM_PROVIDER=stub`, sets
`CAMBRIDGE_LLM_MODEL=curated-stub-v1` and clears `CAMBRIDGE_LLM_API_KEY` before
importing the app. Without that, a developer with a real `.env` would have the
suite silently spend tokens, and the "missing key" test would pass a key to the
endpoint. Provider tests use `httpx.MockTransport`, so they are deterministic
and offline.

## Adding another provider

1. Create `engines/exercise/llm/<name>.py` with `name`, `model` and
   `generate_exercise`, following `deepseek.py`.
2. Map HTTP and parsing errors to `ExerciseGenerationUnavailable` with a
   `reason` in `details`.
3. Add the provider (and any aliases) to `get_provider` and, if it uses the
   local bank, to `STUB_PROVIDERS`.
4. Keep the payload shape identical; do not return text to the UI directly.
5. Add tests with `httpx.MockTransport`, as in
   `backend/tests/test_deepseek_provider.py`.
