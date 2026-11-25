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

PROMPT_VERSION = "v3"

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
      "options": [string, ...],          // MULTIPLE_CHOICE and TRUE_FALSE
      "answer": string,                  // value chosen from "options"
      "answers": [string, ...],          // written formats: every accepted variant
{key_word_line}      "tests_contrast": boolean,         // true when the keyed answer is NOT the focus structure
      "contrast_with": string | null,    // the competing structure that is correct
      "explanation": string
    }}
  ]
}}
Rules:
- Every item must have exactly one defensible answer.
- Distractors must be plausible but unambiguously wrong.
- The explanation must justify the answer with the deciding cue in the item,
  not merely by naming the target topic.
- Do not invent topic IDs outside the supplied list.
- When contrast is requested, at least one item must be answered with a
  competing structure instead of the focus structure: put the deciding cue in
  the sentence (a time expression, a stative verb, a temporary situation) and
  name the rejected form, including the focus structure, in that item's
  explanation to say why it does not fit.
- Mark such an item "tests_contrast": true and name the winning structure in
  "contrast_with". Every other item sets "tests_contrast" to false and
  "contrast_with" to null.
- The title and instructions must not reveal which structure is correct.
- Write all content in natural {info["language"]} appropriate to the level.
- Use only the exercise types listed above; they are the formats this exam uses.
"""


# English remains the default so callers that predate the language dimension
# keep working unchanged.
SYSTEM_INSTRUCTIONS = system_instructions("en")


def build_prompt(request: GenerationRequest) -> str:
    language = language_of(request.level)
    info = LANGUAGE_WRITERS.get(language, LANGUAGE_WRITERS["en"])
    focus_text = (
        ", ".join(request.focus) or "the level-appropriate core of the topic"
    )

    # A guide block may be practised without a catalogue topic. Without this the
    # prompt fell back to "any topic available at this level", which invites the
    # model to write about whatever it likes instead of the grammar just read.
    # When both exist the block is named first: the catalogue topic is broader,
    # and leading with it made "Present Continuous" produce present perfect items.
    if request.block_label and request.topic_id:
        topic_text = (
            f"{request.block_label} (catalogue topic {request.topic_id}"
            + (f", {request.topic_name})" if request.topic_name else ")")
        )
        topics_rule = f"- Use only this topic id: \"{request.topic_id}\"."
    elif request.topic_id:
        topic_text = request.topic_id
        if request.topic_name:
            topic_text += f" ({request.topic_name})"
        topics_rule = "- Use only topic ids from the supplied list."
    else:
        topic_text = request.block_label or "any topic available at this level"
        topics_rule = (
            "- This exercise is not tied to a catalogue topic: return an empty "
            '\"topics\" array.'
        )

    # The validator checks the shape of these formats, so the writer has to be
    # told it. Without it the model wrote a sensible transformation whose key
    # word was only implied, which the validator rejects: the key word must be
    # printed in the prompt, which is also what the learner reads.
    format_line = ""
    if request.exercise_type == "KEY_WORD_TRANSFORMATION":
        format_line = (
            "- Each prompt has exactly three lines: the original sentence, then "
            "the key word alone in CAPITALS on its own line, then the beginning "
            "of the second sentence with a ___ gap. The key_word field repeats "
            "that word. Answers contain only the words that replace the gap, "
            "never the whole sentence, and never change the key word itself.\n"
        )
    elif request.exercise_type == "TRUE_FALSE":
        format_line = (
            "- Each item states one claim about the language point in \"prompt\". "
            "Every item MUST include \"options\" with exactly two entries, the two "
            "truth values in the language of the content (for Norwegian: "
            '[\"Sant\", \"Usant\"]; for English: [\"True\", \"False\"]), and '
            "\"answer\" set to exactly one of them. Do not use \"answers\", and do "
            "not leave \"options\" out. The explanation says what makes the claim "
            "true or false, quoting the part of the claim that decides it.\n"
        )
    elif request.exercise_type == "WORD_FORMATION":
        format_line = (
            "- Each prompt is one sentence with a ___ gap followed by the base "
            "word in CAPITALS in brackets, for example \"... (DEVELOP)\". "
            "Answers are the single transformed word that fills the gap.\n"
        )

    difficulty = request.difficulty or "level-appropriate"
    part_text = f"exam part {request.part}" if request.part else "a general practice exercise"
    # Only practice started from a lesson asks for contrast items, and only
    # where there is a set of options to contrast with. A transformation has no
    # options, so the instruction would be meaningless there.
    wants_contrast = request.block_label and request.exercise_type in (
        "MULTIPLE_CHOICE",
        "OPEN_CLOZE",
    )
    contrast_line = (
        f"- Contrast: at least one item must be answered with a structure other "
        f"than {request.block_label}, decided by an explicit cue in the sentence. "
        f"Do not let the focus structure win every item.\n"
        if wants_contrast
        else ""
    )
    return (
        f"{system_instructions(language)}\n"
        f"Request:\n"
        f"- Exam: {info['exam']}\n"
        f"- Level: {level_label(request.level)}\n"
        f"- Language of the content: {info['language']}\n"
        f"- Topic: {topic_text}\n"
        f"- Level focus: {focus_text}\n"
        f"- Exercise type: {request.exercise_type}\n"
        f"- Format: {part_text}\n"
        f"- Target difficulty: {difficulty}\n"
        f"{format_line}"
        f"{contrast_line}"
        f"{topics_rule}\n"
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
