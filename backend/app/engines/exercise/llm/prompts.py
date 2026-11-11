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
