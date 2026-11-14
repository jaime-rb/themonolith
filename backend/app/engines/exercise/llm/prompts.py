"""Prompt construction.

Prompts are versioned so that generated exercises can be traced back to the
instructions that produced them. The offline stub records the prompt even
though it does not send it to a model.
"""

from __future__ import annotations

from app.constants import (
    LANGUAGE_EXERCISE_TYPES,
    LANGUAGE_LEVELS,
    LANGUAGE_SKILLS,
    level_cefr,
    level_language,
)
from app.engines.exercise.llm.base import GenerationRequest

PROMPT_VERSION = "v2"

# Who writes the items, and in which language. The exam name is what the model
# is actually being asked to imitate, so it is stated rather than implied: an
# item writer told "Norskprøven" produces Norwegian, while one told nothing
# defaults to English whatever the level says.
LANGUAGE_WRITERS: dict[str, dict[str, str]] = {
    "en": {
        "writer": "an experienced Cambridge English item writer",
        "listening_writer": "an experienced Cambridge English listening item writer",
        "exam": "Cambridge English",
        "language": "English",
    },
    "no": {
        "writer": "an experienced Norskprøven item writer",
        "listening_writer": "an experienced Norskprøven listening item writer",
        "exam": "Norskprøven",
        "language": "Norwegian (bokmål)",
    },
}


def _writer(language: str, key: str = "writer") -> dict[str, str]:
    return LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"]) | {"key": key}


def language_of(level: str | None) -> str:
    return level_language(level)


def level_label(level: str | None) -> str:
    """How a level is named to the model: ``B1``, never ``NO:B1``.

    The prefixed key is an internal identifier. Sending it verbatim invites the
    model to echo "NO:B1" into the exercise, and it says nothing about the exam.
    """

    return level_cefr(level) or "the requested level"


def system_instructions(language: str) -> str:
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    levels = " | ".join(f'"{value}"' for value in LANGUAGE_LEVELS.get(language, ()))
    skills = " | ".join(f'"{value}"' for value in LANGUAGE_SKILLS.get(language, ()))
    types = " | ".join(
        f'"{value}"' for value in LANGUAGE_EXERCISE_TYPES.get(language, ())
    )
    # The key word slot only exists for the Cambridge transformation format.
    # Leaving it in a Norskprøven prompt invites the model to write one.
    key_word_line = (
        '      "key_word": string,                // KEY_WORD_TRANSFORMATION only\n'
        if "KEY_WORD_TRANSFORMATION" in LANGUAGE_EXERCISE_TYPES.get(language, ())
        else ""
    )
    return f"""You are {info["writer"]}.
Create a single exercise that matches the requested level, exercise type and
learning objectives for {info["exam"]}. Return strictly valid JSON with this shape:
{{
  "title": string,
  "level": {levels},
  "skill": {skills},
  "exercise_type": {types},
  "part": integer | null,
  "difficulty": 1-5,
  "instructions": string,
  "context": string | null,
  "topics": [TOPIC_ID, ...],
  "items": [
    {{
      "prompt": string,
      "options": [string, ...],          // MULTIPLE_CHOICE only
      "answer": string,                  // MULTIPLE_CHOICE only
      "answers": [string, ...],          // other types, all accepted variants
{key_word_line}      "explanation": string
    }}
  ]
}}
Rules:
- Every item must have exactly one defensible answer.
- Distractors must be plausible but unambiguously wrong.
- The explanation must justify the answer using the target topic.
- Do not invent topic IDs outside the supplied list.
- Write all content in natural {info["language"]} appropriate to the level.
- Use only the exercise types listed above; they are the formats this exam uses.
"""


# English remains the default so callers that predate the language dimension
# keep working unchanged.
SYSTEM_INSTRUCTIONS = system_instructions("en")


def build_prompt(request: GenerationRequest, focus: list[str] | None = None) -> str:
    language = language_of(request.level)
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    focus_text = ", ".join(focus or []) or "the level-appropriate core of the topic"
    topic_text = request.topic_id or "any topic available at this level"
    difficulty = request.difficulty or "level-appropriate"
    part_text = f"exam part {request.part}" if request.part else "a general practice exercise"
    return (
        f"{system_instructions(language)}\n"
        f"Request:\n"
        f"- Exam: {info['exam']}\n"
        f"- Level: {level_label(request.level)}\n"
        f"- Language of the content: {info['language']}\n"
        f"- Topic: {topic_text}"
        + (f" ({request.topic_name})" if request.topic_name else "")
        + f"\n- Level focus: {focus_text}\n"
        f"- Exercise type: {request.exercise_type}\n"
        f"- Format: {part_text}\n"
        f"- Target difficulty: {difficulty}\n"
    )


_LISTENING_TEMPLATE = """You are __WRITER__ (__EXAM__).
The user supplies the transcript of their own audio recording. Write
comprehension items that can only be answered by listening carefully to that
transcript. Do not invent facts that are not in it. Reply with valid JSON only:
{
  "title": string,
  "instructions": string,
  "topics": [TOPIC_ID, ...],
  "items": [
    {
      "prompt": string,
      "options": [string, ...],          // MULTIPLE_CHOICE only, 3 or 4 options
      "answer": string,                  // MULTIPLE_CHOICE only, exactly one option
      "answers": [string, ...],          // OPEN_CLOZE only, all accepted variants
      "explanation": string             // must quote or paraphrase the transcript
    }
  ]
}
Rules:
- Exactly one defensible answer per item.
- Distractors must be plausible and clearly wrong according to the transcript.
- Test gist, detail, attitude, opinion or inference, not spelling trivia.
- Write everything in __LANGUAGE__, at the CEFR level requested.
- Use only topic ids from the supplied list.
- Never mention that the exercise was auto-generated.
"""


def listening_system_instructions(language: str) -> str:
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    return (
        _LISTENING_TEMPLATE.replace("__WRITER__", info["listening_writer"])
        .replace("__EXAM__", info["exam"])
        .replace("__LANGUAGE__", info["language"])
    )


LISTENING_SYSTEM_INSTRUCTIONS = listening_system_instructions("en")


def build_listening_prompt(
    *,
    level: str,
    part: int,
    exercise_type: str,
    item_count: int,
    transcript: str,
    topic_ids: list[str],
    instruction: str | None = None,
) -> str:
    """Prompt for items written from a transcript the user already owns."""

    allowed = ", ".join(topic_ids) or "(no topic list supplied)"
    extra = f"\nTask instruction given by the user: {instruction}" if instruction else ""
    language = language_of(level)
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    return (
        f"{listening_system_instructions(language)}\n"
        f"Request:\n"
        f"- Exam: {info['exam']}\n"
        f"- Level: {level_label(level)}\n"
        f"- Language of the content: {info['language']}\n"
        f"- Exam part: {part}\n"
        f"- Item type: {exercise_type}\n"
        f"- Number of items: {item_count}\n"
        f"- Allowed topic ids: {allowed}"
        f"{extra}\n\n"
        f"Transcript:\n\"\"\"\n{transcript}\n\"\"\"\n"
    )


_AUTO_PAPER_TEMPLATE = """You are __WRITER__ and script author (__EXAM__). Write an ORIGINAL listening script for one part of the paper, then
write comprehension items about that script. The script must sound like real
speech, not a written essay: natural fillers, false starts, rephrasing and
turn-taking are welcome where the format allows them. Reply with valid JSON only:
{
  "title": string,
  "transcript": string,               // the script, in plain prose or dialogue
  "topics": [TOPIC_ID, ...],
  "items": [
    {
      "prompt": string,
      "options": [string, ...],          // MULTIPLE_CHOICE only, 3 or 4 options
      "answer": string,                  // MULTIPLE_CHOICE only, exactly one option
      "answers": [string, ...],          // OPEN_CLOZE only, all accepted variants
      "explanation": string             // must quote or paraphrase the transcript
    }
  ]
}
Rules:
- The transcript is the only source of truth: every answer must be provable from it.
- Exactly one defensible answer per item; distractors must be clearly wrong.
- Match the part format: the number of items and the item type are fixed.
- The script must be long enough for the part (roughly the stated word count).
- Original content only: do not reproduce published __EXAM__ material.
- Write everything in __LANGUAGE__.
- Use only topic ids from the supplied list.
- Never mention that the exercise was auto-generated.
"""


def auto_paper_system_instructions(language: str) -> str:
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    return (
        _AUTO_PAPER_TEMPLATE.replace("__WRITER__", info["writer"])
        .replace("__EXAM__", info["exam"])
        .replace("__LANGUAGE__", info["language"])
    )


AUTO_PAPER_SYSTEM_INSTRUCTIONS = auto_paper_system_instructions("en")


def build_auto_paper_prompt(
    *,
    level: str,
    part: int,
    part_name: str,
    exercise_type: str,
    item_count: int,
    target_words: int,
    topic_ids: list[str],
    theme: str | None = None,
    instruction: str | None = None,
) -> str:
    """Prompt that writes both the script and the items for one part."""

    allowed = ", ".join(topic_ids) or "(no topic list supplied)"
    theme_line = (
        f"- Theme requested by the learner: {theme}\n"
        if theme
        else "- Theme: choose any plausible everyday or exam-style topic.\n"
    )
    extra = f"- Extra instruction: {instruction}\n" if instruction else ""
    language = language_of(level)
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    return (
        f"{auto_paper_system_instructions(language)}\n"
        f"Request:\n"
        f"- Exam: {info['exam']}\n"
        f"- Level: {level_label(level)}\n"
        f"- Language of the content: {info['language']}\n"
        f"- Exam part: {part} ({part_name})\n"
        f"- Item type: {exercise_type}\n"
        f"- Number of items: {item_count}\n"
        f"- Target script length: about {target_words} words\n"
        f"- Allowed topic ids: {allowed}\n"
        f"{theme_line}{extra}"
    )
