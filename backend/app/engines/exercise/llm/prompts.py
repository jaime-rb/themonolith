"""Prompt construction.

Prompts are versioned so that generated exercises can be traced back to the
instructions that produced them. The offline stub records the prompt even
though it does not send it to a model.
"""

from __future__ import annotations

from app.engines.exercise.llm.base import GenerationRequest

PROMPT_VERSION = "v1"

SYSTEM_INSTRUCTIONS = """You are an experienced Cambridge English item writer.
Create a single exercise that matches the requested level, exercise type and
learning objectives. Return strictly valid JSON with this shape:
{
  "title": string,
  "level": "A2" | "B1" | "B2" | "C1" | "C2",
  "skill": "READING" | "USE_OF_ENGLISH" | "WRITING" | "LISTENING" | "SPEAKING",
  "exercise_type": "MULTIPLE_CHOICE" | "OPEN_CLOZE" | "WORD_FORMATION" | "KEY_WORD_TRANSFORMATION",
  "part": integer | null,
  "difficulty": 1-5,
  "instructions": string,
  "context": string | null,
  "topics": [TOPIC_ID, ...],
  "items": [
    {
      "prompt": string,
      "options": [string, ...],          // MULTIPLE_CHOICE only
      "answer": string,                  // MULTIPLE_CHOICE only
      "answers": [string, ...],          // other types, all accepted variants
      "key_word": string,                // KEY_WORD_TRANSFORMATION only
      "explanation": string
    }
  ]
}
Rules:
- Every item must have exactly one defensible answer.
- Distractors must be plausible but unambiguously wrong.
- The explanation must justify the answer using the target topic.
- Do not invent topic IDs outside the supplied list.
- Use natural English appropriate to the level.
"""


def build_prompt(request: GenerationRequest, focus: list[str] | None = None) -> str:
    focus_text = ", ".join(focus or []) or "the level-appropriate core of the topic"
    topic_text = request.topic_id or "any topic available at this level"
    difficulty = request.difficulty or "level-appropriate"
    part_text = f"exam part {request.part}" if request.part else "a general practice exercise"
    return (
        f"{SYSTEM_INSTRUCTIONS}\n"
        f"Request:\n"
        f"- Level: {request.level}\n"
        f"- Topic: {topic_text}"
        + (f" ({request.topic_name})" if request.topic_name else "")
        + f"\n- Level focus: {focus_text}\n"
        f"- Exercise type: {request.exercise_type}\n"
        f"- Format: {part_text}\n"
        f"- Target difficulty: {difficulty}\n"
    )


LISTENING_SYSTEM_INSTRUCTIONS = """You are an experienced Cambridge English listening item writer.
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
- Keep the language and paraphrase level appropriate to the CEFR level requested.
- Use only topic ids from the supplied list.
- Never mention that the exercise was auto-generated.
"""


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
    return (
        f"{LISTENING_SYSTEM_INSTRUCTIONS}\n"
        f"Request:\n"
        f"- Level: {level}\n"
        f"- Exam part: {part}\n"
        f"- Item type: {exercise_type}\n"
        f"- Number of items: {item_count}\n"
        f"- Allowed topic ids: {allowed}"
        f"{extra}\n\n"
        f"Transcript:\n\"\"\"\n{transcript}\n\"\"\"\n"
    )


AUTO_PAPER_SYSTEM_INSTRUCTIONS = """You are an experienced Cambridge English item writer and
script author. Write an ORIGINAL listening script for one part of the paper, then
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
- Original content only: do not reproduce published Cambridge material.
- Use only topic ids from the supplied list.
- Never mention that the exercise was auto-generated.
"""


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
    return (
        f"{AUTO_PAPER_SYSTEM_INSTRUCTIONS}\n"
        f"Request:\n"
        f"- Level: {level}\n"
        f"- Exam part: {part} ({part_name})\n"
        f"- Item type: {exercise_type}\n"
        f"- Number of items: {item_count}\n"
        f"- Target script length: about {target_words} words\n"
        f"- Allowed topic ids: {allowed}\n"
        f"{theme_line}{extra}"
    )
