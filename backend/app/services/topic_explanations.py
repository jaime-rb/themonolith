"""Guide-driven lessons: the imported grammar syllabus, its explanations, and
when each block was last practised.

The lesson screen used to list hand-written lessons. It now lists the blocks of
the Cambridge grammar guides that ship in ``data/lessons/<language>/<LEVEL>.json``
(18–21 categories per level, 588 blocks in total), in file order, because that
order is the teaching order and reshuffling it would make the syllabus harder to
follow.

Two things happen per block:

* an **explanation**, generated the first time it is opened and cached forever;
* **practice**, generated on demand.

Every block is practicable. The guide is finer-grained than the exercise
catalogue — "Present Continuous" is taught as its own block but practised inside
``PRESENT_TENSES`` — so a block links to a catalogue topic when one matches, and
otherwise its exercise is generated from the block itself: its name as the topic
and its subtopics as the focus. Those exercises carry no catalogue topic; they are
tagged with the block instead, which is also what "last practised" reads.
"""

from __future__ import annotations

import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import (
    LANGUAGE_EXERCISE_TYPES,
    level_cefr,
    level_language,
)
from app.engines.exercise.llm import (
    bank_coverage,
    get_provider,
    is_stub_provider,
)
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.models import Attempt, Exercise, Lesson, Topic, TopicExplanation

# Bumping this makes stored explanations stale without a migration. It is stored
# on each row so a half-migrated cache cannot pretend to be current.
EXPLANATION_PROMPT_VERSION = "v1"

# The prompt is the operator's own wording, kept verbatim. Only the level and the
# block name are interpolated. Reformatting it would change what the model
# produces, and the six sections below are what the renderer and the learner
# expect to find.
EXPLANATION_PROMPT = """# ROLE
Act as an expert English grammar teacher specializing in the Cambridge English \
levels (A1–C2). Your task is to explain any grammar topic clearly, accurately \
and concisely, adapting the explanation to the specified level.

# INPUT

- **Level:** {level}
- **Grammar topic:** {topic}

# INSTRUCTIONS
Create a short, structured explanation of the grammar topic using the following \
sections:

### 1. What is it?
Briefly explain what the grammar topic is and what it is used for.

### 2. Form
Explain how the structure is formed.
Include affirmative, negative and interrogative forms when relevant.
Use formulas or tables if they make the explanation clearer.

### 3. Uses
Explain the main situations in which this grammar structure is used.
Focus on the uses that are relevant to the specified level.

### 4. Examples
Provide 3–5 natural examples in English.
Include the Spanish translation of each example.
Highlight the relevant grammatical structure in **bold**.

### 5. Common mistakes
Include 2–3 common mistakes that Spanish-speaking learners typically make.
Show the incorrect version and its corrected version, with a brief explanation.

### 6. Remember
Finish with a short summary of the most important points (1–2 sentences).

# STYLE AND QUALITY RULES

- Keep the explanation concise and easy to understand (approximately 2–3 minutes \
of reading).
- Adapt the vocabulary, terminology and depth of explanation to the specified \
Cambridge level.
- Use clear, natural and practical English.
- Avoid unnecessary technical terminology and lengthy theoretical explanations.
- Use tables when they make grammatical structures easier to understand.
- Highlight important structures and patterns in **bold**.
- Use realistic examples that learners could encounter in everyday communication \
or exams.
- Point out relevant differences between English and Spanish when useful.
- Do not explain unrelated grammar topics.
- Do not oversimplify rules or present exceptions as absolute rules.
- Prioritise clarity, accuracy and practical understanding.

# OUTPUT
Return only the grammar explanation using the six sections above.
Do not include an introduction, closing comments or additional suggestions."""

# Norwegian: same six sections and the same rules, but the prose is Spanish and
# the examples are Bokmål. Two things forced this. The guides the operator
# supplied are written in Spanish, and an A1 learner cannot read a grammar
# explanation in Norwegian; keeping the English prompt verbatim would have asked
# the model to explain Norwegian grammar as if it were English.
EXPLANATION_PROMPT_NO = """# ROL
Actúa como un profesor experto de gramática noruega (bokmål) especializado en los niveles de Norskprøven (A1–C1).
Tu tarea es explicar cualquier tema gramatical con claridad, precisión y concisión, adaptando la explicación al nivel indicado.

# ENTRADA

- **Nivel:** {level}
- **Tema gramatical:** {topic}

# INSTRUCCIONES
Crea una explicación breve y estructurada del tema gramatical con las siguientes secciones:

### 1. ¿Qué es?
Explica brevemente qué es el tema gramatical y para qué se usa.

### 2. Forma
Explica cómo se forma la estructura.
Incluye las formas afirmativa, negativa e interrogativa cuando sean relevantes.
Usa fórmulas o tablas si aclaran la explicación.

### 3. Usos
Explica las principales situaciones en las que se usa esta estructura.
Céntrate en los usos relevantes para el nivel indicado.

### 4. Ejemplos
Proporciona 3–5 ejemplos naturales en noruego bokmål.
Incluye la traducción al español de cada ejemplo.
Resalta en **negrita** la estructura gramatical relevante.

### 5. Errores frecuentes
Incluye 2–3 errores frecuentes que suelen cometer los hispanohablantes.
Muestra la versión incorrecta y la corregida, con una breve explicación.

### 6. Recuerda
Termina con un resumen breve de los puntos más importantes (1–2 frases).

# REGLAS DE ESTILO Y CALIDAD

- Mantén la explicación breve y fácil de entender (aproximadamente 2–3 minutos de lectura).
- Adapta el vocabulario, la terminología y la profundidad al nivel indicado.
- Escribe la explicación en español claro y natural; el noruego se reserva para los ejemplos.
- Evita terminología técnica innecesaria y explicaciones teóricas largas.
- Usa tablas cuando faciliten la comprensión de las estructuras.
- Resalta en **negrita** las estructuras y patrones importantes.
- Usa ejemplos realistas que el alumno pueda encontrar en la vida cotidiana o en el examen.
- Señala las diferencias relevantes entre el noruego y el español cuando sea útil.
- No expliques temas gramaticales que no estén relacionados.
- No simplifiques las reglas en exceso ni presentes las excepciones como reglas absolutas.
- Prioriza la claridad, la precisión y la comprensión práctica.

# SALIDA
Devuelve únicamente la explicación con las seis secciones anteriores.
No incluyas introducción, despedida ni sugerencias adicionales."""

EXPLANATION_PROMPTS: dict[str, str] = {
    "en": EXPLANATION_PROMPT,
    "no": EXPLANATION_PROMPT_NO,
}


def explanation_prompt(language: str) -> str:
    """The prompt for a language, falling back to English.

    The version stored on each cached row identifies the six-section contract,
    which is identical in both languages; only the wording is translated.
    """

    return EXPLANATION_PROMPTS.get(language, EXPLANATION_PROMPT)



class GuideError(Exception):
    """The request cannot be satisfied."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


# --- Guides on disk --------------------------------------------------------


def guide_path(settings: Settings, language: str, level: str) -> Path:
    """Where one level's guide lives, e.g. ``data/lessons/en/B1.json``.

    The file is named by the CEFR band, not by the level key, so a Norwegian
    guide is ``no/B1.json`` and not ``no/NO:B1.json``: the folder already says
    which language it is.
    """

    return settings.lesson_guides_dir / language / f"{level_cefr(level)}.json"


def load_guide(settings: Settings, language: str, level: str) -> dict[str, Any]:
    path = guide_path(settings, language, level)
    if not path.exists():
        raise GuideError(f"No guide for {level} in {language}.", code="not_found")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        # A malformed guide is an operator error, not a user error, so it must
        # be loud rather than showing an empty syllabus.
        raise GuideError(f"Guide {path.name} is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("categories"), list):
        raise GuideError(f"Guide {path.name} has no 'categories' list.")
    return payload


def available_levels(settings: Settings, language: str) -> list[str]:
    """Levels that actually have a guide file, in CEFR order."""

    folder = settings.lesson_guides_dir / language
    if not folder.exists():
        return []
    found = {path.stem.upper() for path in folder.glob("*.json")}
    order = ["A1", "A2", "B1", "B2", "C1", "C2"]
    return [band for band in order if band in found]


def guide_block(settings: Settings, language: str, level: str, slug: str) -> dict[str, Any]:
    """One block by its slug, with the category it sits in.

    Blocks are what a URL points at, so this is the lookup every lesson request
    goes through: an unknown slug is a 404, never a guessed block.
    """

    guide = load_guide(settings, language, level)
    for category in guide["categories"]:
        for block in category.get("blocks") or []:
            if str(block.get("slug") or "") == slug:
                return {
                    "level": level,
                    "language": language,
                    "category": str(category.get("name") or ""),
                    "topic": str(block.get("topic") or ""),
                    "subtopics": [str(item) for item in block.get("subtopics") or []],
                    "description": str(block.get("description") or ""),
                    "slug": slug,
                    "topic_id": block.get("topic_id"),
                }
    raise GuideError(
        f"No block '{slug}' at {level} in {language}.", code="not_found"
    )


# --- Practice links --------------------------------------------------------


def block_focus(block: dict[str, Any]) -> list[str]:
    """What to aim the exercise at: the block's subtopics, or its description.

    English guides list subtopics; the Norwegian ones describe the block in one
    sentence. Either way the exercise must be about this block, not about the
    broader catalogue topic, so the more specific text is what gets sent.
    """

    subtopics = [str(item) for item in block.get("subtopics") or [] if str(item).strip()]
    if subtopics:
        return subtopics
    description = str(block.get("description") or "").strip()
    return [description] if description else []


def block_key(language: str, level: str, slug: str) -> str:
    """The stable tag stored on an exercise generated from a block.

    ``en:B1:present-continuous``. It is what "last practised" is grouped by, so
    it must not change when the guide is re-imported; the slug is stable for that
    reason.
    """

    return f"{language}:{level_cefr(level)}:{slug}"


# Formats a single block can be practised in. Matching is deliberately absent:
# its items share one pool of headings or endings, which the per-item contract of
# lesson practice cannot express yet. Gapped text is absent for the same reason
# in Cambridge, where the gaps draw from one pool of sentences.
#
# TRUE_FALSE belongs here because each item carries its own two options, which is
# exactly the shape the contract supports. It is also the second format the
# Norwegian catalogue declares, so leaving it out left every Norwegian block with
# a single format and hid the selector entirely.
BLOCK_EXERCISE_TYPES: tuple[str, ...] = (
    "MULTIPLE_CHOICE",
    "OPEN_CLOZE",
    "TRUE_FALSE",
    "KEY_WORD_TRANSFORMATION",
    "WORD_FORMATION",
)


def exercise_options(
    db: Session,
    settings: Settings,
    *,
    language: str,
    level: str,
    topic_id: str | None,
) -> list[str]:
    """Formats the learner can choose for this block, in a stable order.

    The catalogue decides first: a block that still maps to a topic inherits that
    topic's declared formats. A block with no topic is still practicable, so it
    falls back to the language's formats that need no shared pool.

    With the offline bank the list is narrowed once more, to formats the bank can
    actually serve. A selector button that returns 503 is worse than a button
    that is not there: the point of the list is that every option works.
    """

    language_types = LANGUAGE_EXERCISE_TYPES.get(language, BLOCK_EXERCISE_TYPES)
    allowed = [value for value in language_types if value in BLOCK_EXERCISE_TYPES]
    if not allowed:
        allowed = ["MULTIPLE_CHOICE"]

    topic = db.get(Topic, topic_id) if topic_id else None
    if topic is not None and topic.active:
        declared = [value for value in (topic.exercise_types or []) if value in allowed]
        if declared:
            allowed = declared

    if not is_stub_provider(settings.llm_provider):
        return allowed

    coverage = bank_coverage(settings.examples_dir, level)
    if topic is not None:
        available = set(coverage.get(str(topic.id), {}))
    else:
        # A topic-less exercise is served from any exercise of that level and
        # type, so the union is what the bank can answer.
        available = {
            exercise_type
            for counts in coverage.values()
            for exercise_type in counts
        }
    narrowed = [value for value in allowed if value in available]
    # An empty list would hide the selector entirely and look like a bug; the
    # declared formats stay, and the 503 that follows explains the bank coverage.
    return narrowed or allowed


def resolve_topic_id(db: Session, level: str, topic_id: str | None) -> str | None:
    """Keep a guide's topic link only while it still points at a real topic.

    The link is written when the guide is normalised, so it can outlive the topic
    catalogue it was built from. A dead link would make generation fail with a
    confusing 400, so it is dropped here and the block falls back to block-driven
    practice.
    """

    if not topic_id:
        return None
    topic = db.get(Topic, topic_id)
    if topic is None or not topic.active or level not in (topic.levels or []):
        return None
    return topic_id


# --- Last practised --------------------------------------------------------


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes even for timezone-aware columns."""

    if value is None:
        return None
    if value.tzinfo is None:
        from datetime import timezone

        return value.replace(tzinfo=timezone.utc)
    return value


def last_practised(
    db: Session, user_id: int | None, keys: list[str]
) -> dict[str, datetime]:
    """When each block was last practised, by block tag.

    "Practised" means "an exercise generated from this block was submitted".
    Reading the explanation does not count: a header that says "practised" when
    the learner only read the theory would be a lie, and the learner asked for
    the last time it was *studied* in the sense of worked on.

    Blocks practised through the topic catalogue are deliberately not counted
    here. Those exercises are tagged with a topic, not with a block, and claiming
    that practising PRESENT_TENSES means the "Present Continuous" block was
    studied would overstate it.
    """

    if not keys or not user_id:
        return {}
    rows = db.execute(
        select(Exercise.guide_block, func.max(Attempt.created_at))
        .join(Attempt, Attempt.exercise_id == Exercise.id)
        .where(Attempt.user_id == user_id, Exercise.guide_block.in_(keys))
        .group_by(Exercise.guide_block)
    ).all()
    result: dict[str, datetime] = {}
    for key, last in rows:
        stamp = _as_utc(last if isinstance(last, datetime) else None)
        if stamp is not None:
            result[str(key)] = stamp
    return result


def explained_blocks(
    db: Session, *, language: str, levels: list[str]
) -> set[tuple[str, str]]:
    """Blocks whose explanation already exists, as ``(level, slug)`` pairs.

    The list marks these so the screen can send the learner straight to practice
    instead of opening a block just to see text that is already written. The cache
    is shared, so this means "the text exists", not "this profile read it"; the
    wording on screen has to keep that distinction.
    """

    if not levels:
        return set()
    rows = db.execute(
        select(TopicExplanation.level_code, TopicExplanation.topic_key).where(
            TopicExplanation.language == language,
            TopicExplanation.level_code.in_(levels),
        )
    ).all()
    return {(str(level), str(key)) for level, key in rows}


# --- Listing ---------------------------------------------------------------


def list_guides(
    db: Session,
    settings: Settings,
    *,
    language: str,
    user_id: int | None,
    level: str | None = None,
) -> dict[str, Any]:
    """Categories and blocks in guide order, for one level or for all of them.

    The screen asks for one level — the one the learner is practising — so this
    reads a single guide file instead of the whole library. Passing no level
    returns every guide, which is what a syllabus overview would need.

    A level with no guide is not an error: C2 has no syllabus by design, and the
    screen has to say so rather than show a broken panel.
    """

    bands = available_levels(settings, language)
    if not bands:
        raise GuideError(f"No guides for {language}.", code="not_found")

    if level:
        if level_language(level) != language:
            raise GuideError(
                f"{level} is not a level of {language}.", code="invalid_request"
            )
        band = level_cefr(level)
        if band not in bands:
            return {
                "language": language,
                "levels": [],
                "sections": [],
                "requested_level": level,
            }
        bands = [band]

    sections: list[dict[str, Any]] = []
    # One query for the whole level's practice history, instead of one per block.
    keys: list[str] = []
    per_level_blocks: list[tuple[str, list[dict[str, Any]]]] = []

    for band in bands:
        # Named apart from the `level` parameter: the loop used to overwrite it,
        # which made the response report the last band as the requested one.
        level_id = f"{language.upper()}:{band}" if language != "en" else band
        guide = load_guide(settings, language, level_id)
        blocks: list[dict[str, Any]] = []
        for category in guide["categories"]:
            for block in category.get("blocks") or []:
                slug = str(block.get("slug") or "")
                if not slug:
                    continue
                keys.append(block_key(language, level_id, slug))
                blocks.append(
                    {
                        "level": level_id,
                        "category": str(category.get("name") or ""),
                        "topic": str(block.get("topic") or ""),
                        "subtopics": [
                            str(item) for item in block.get("subtopics") or []
                        ],
                        "description": str(block.get("description") or ""),
                        "slug": slug,
                        "topic_id": resolve_topic_id(
                            db, level_id, block.get("topic_id")
                        ),
                        "key": block_key(language, level_id, slug),
                    }
                )
        per_level_blocks.append((band, blocks))

    practised = last_practised(db, user_id, keys)
    explained = explained_blocks(
        db,
        language=language,
        levels=[f"{language.upper()}:{band}" if language != "en" else band for band in bands],
    )

    for band, blocks in per_level_blocks:
        if not blocks:
            continue
        # Group by category while keeping first-appearance order: the guide's
        # categories are not repeated across a level, but relying on that would
        # make the list silently depend on how the file is written.
        categories: list[dict[str, Any]] = []
        by_name: dict[str, dict[str, Any]] = {}
        for block in blocks:
            name = block["category"]
            entry = by_name.get(name)
            if entry is None:
                entry = {"name": name, "blocks": []}
                by_name[name] = entry
                categories.append(entry)
            stamp = practised.get(block["key"])
            entry["blocks"].append(
                {
                    "topic": block["topic"],
                    "subtopics": block["subtopics"],
                    "description": block["description"],
                    "slug": block["slug"],
                    "level": block["level"],
                    "topic_id": block["topic_id"],
                    "last_practised_at": stamp.isoformat() if stamp else None,
                    "has_explanation": (block["level"], block["slug"]) in explained,
                }
            )
        # The full level key, not the bare band: the blocks already carry it,
        # and "A2" alone was ambiguous once Norwegian shared the CEFR scale.
        level_id = f"{language.upper()}:{band}" if language != "en" else band
        sections.append({"level": level_id, "categories": categories})

    return {
        "language": language,
        "levels": [section["level"] for section in sections],
        "sections": sections,
        "requested_level": level or None,
    }


# --- Lesson coverage -------------------------------------------------------


@lru_cache(maxsize=32)
def _guide_topic_ids(path: str, mtime: float) -> frozenset[str]:
    """Topic ids a guide file maps to, cached by file version.

    ``mtime`` is part of the key so an edited guide is re-read instead of being
    served from the previous version. The practice list is fetched on every
    search keystroke, and re-parsing a 90 KB guide each time is wasted work.
    """

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return frozenset(
        str(block["topic_id"])
        for category in payload.get("categories", [])
        for block in category.get("blocks") or []
        if block.get("topic_id")
    )


def lesson_topic_ids(
    db: Session, settings: Settings, level: str
) -> frozenset[str]:
    """Catalogue topics that a lesson explains at this level.

    Two things count as "having a lesson", because the app has two kinds:

    * a block of the imported grammar guide that maps to the topic, which is
      what the lessons screen shows and what generates the explanation;
    * a hand-written lesson attached to the topic.

    Everything else is practice-only. That distinction is what the "Lesson" and
    "Extra" tags mean on the practice list: a topic either has theory behind it
    or it is extra practice.
    """

    language = level_language(level)
    covered: set[str] = set()

    path = guide_path(settings, language, level)
    if path.exists():
        covered.update(_guide_topic_ids(str(path), path.stat().st_mtime))

    rows = db.scalars(
        select(Lesson.topic_id).where(
            Lesson.level_code == level,
            Lesson.topic_id.is_not(None),
            Lesson.active.is_(True),
        )
    ).all()
    covered.update(str(topic_id) for topic_id in rows if topic_id)

    return frozenset(covered)


# --- Explanations ----------------------------------------------------------


def get_explanation(
    db: Session, *, language: str, level: str, slug: str
) -> TopicExplanation | None:
    return db.scalar(
        select(TopicExplanation).where(
            TopicExplanation.language == language,
            TopicExplanation.level_code == level,
            TopicExplanation.topic_key == slug,
        )
    )


def serialise_explanation(
    row: TopicExplanation | None, *, block: dict[str, Any]
) -> dict[str, Any]:
    """The explanation payload, with or without a cached body.

    When nothing is cached the block is still returned, so the screen can show
    what it is about and offer to generate the text instead of a blank panel.
    """

    if row is None:
        return {
            "generated": False,
            "level": block["level"],
            "slug": block["slug"],
            "topic": block["topic"],
            "category": block["category"],
            "subtopics": block["subtopics"],
            "description": block["description"],
            "topic_id": block["topic_id"],
            "markdown": None,
            "prompt_version": EXPLANATION_PROMPT_VERSION,
        }
    return {
        "generated": True,
        "level": block["level"],
        "slug": block["slug"],
        "topic": row.title or block["topic"],
        "category": block["category"],
        "subtopics": block["subtopics"],
        "description": block["description"],
        "topic_id": row.topic_id,
        "markdown": row.markdown,
        "provider": row.provider,
        "model": row.model,
        "prompt_version": row.prompt_version,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def explain(
    db: Session,
    settings: Settings,
    *,
    language: str,
    level: str,
    slug: str,
    force: bool = False,
) -> dict[str, Any]:
    """Return the cached explanation, generating it once if there is none.

    A cached explanation is never regenerated unless ``force`` is set: the text is
    a teaching artefact, and silently replacing what the learner read yesterday
    with a differently-worded version is worse than keeping one good copy.
    """

    block = guide_block(settings, language, level, slug)
    topic_id = resolve_topic_id(db, level, block["topic_id"])

    existing = get_explanation(db, language=language, level=level, slug=slug)
    if existing is not None and not force:
        return serialise_explanation(existing, block=block)

    provider = _text_provider(settings)
    prompt = explanation_prompt(language).format(
        level=level_cefr(level), topic=block["topic"]
    )
    markdown = provider.complete_text(prompt)
    markdown = markdown.strip()
    if len(markdown) < 200:
        # A 30-word "explanation" is a failed generation, not a short one, and
        # caching it would make the failure permanent.
        raise ExerciseGenerationUnavailable(
            "The model returned an explanation that is too short to be useful.",
            details={"provider": getattr(provider, "name", ""), "length": len(markdown)},
        )

    if existing is None:
        existing = TopicExplanation(
            language=language, level_code=level, topic_key=slug
        )
        db.add(existing)
    existing.title = block["topic"]
    existing.topic_id = topic_id
    existing.markdown = markdown
    existing.provider = str(getattr(provider, "name", ""))
    existing.model = str(getattr(provider, "model", ""))
    existing.prompt_version = EXPLANATION_PROMPT_VERSION
    db.commit()
    db.refresh(existing)
    return serialise_explanation(existing, block=block)


def _text_provider(settings: Settings):
    """The configured provider, checked for free-text support.

    Exercise generation only ever needs JSON, so the provider protocol does not
    require a text method. Explaining a grammar topic does, and a provider that
    cannot produce text must say so clearly instead of returning JSON wrapped in
    prose.
    """

    provider = get_provider(settings)
    if not hasattr(provider, "complete_text"):
        raise ExerciseGenerationUnavailable(
            "The configured provider cannot write free text, so it cannot "
            "generate explanations. Configure a model provider.",
            details={"provider": str(getattr(provider, "name", ""))},
        )
    return provider
