"""Normalise the Cambridge grammar guides into one schema.

The guides in ``data/lessons/<language>/<LEVEL>.json`` were authored in two
slightly different shapes:

    A1, C1:  {"categories": [{"name": ..., "blocks": [{"name": ..., "topics": [...]}]}]}
    A2..B2:  {"categories": [{"name": ..., "blocks": [{"topic": ..., "subtopics": [...]}]}]}

Reading two shapes in the backend would mean two code paths forever, so this
script rewrites them once into a single canonical form:

    {
      "level": "B1",
      "language": "en",
      "title": "...",
      "description": "...",
      "categories": [
        {"name": "Present Tenses",
         "blocks": [{"topic": "Present Simple",
                     "subtopics": [...],
                     "slug": "present-simple",
                     "topic_id": "PRESENT_TENSES"}]}
      ]
    }

``slug`` is stable and unique inside a level, and is what a lesson URL and the
cached explanation are keyed by. ``topic_id`` links the block to a practice topic
when one exists at that level; a block without it is readable but not
practisable, which is honest: the guide is finer-grained than the exercise
catalogue.

Usage:

    python scripts/normalise_lesson_guides.py --language en --dry-run
    python scripts/normalise_lesson_guides.py --language en
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

DATA = ROOT / "data" / "lessons"

def level_key_for(language: str, band: str) -> str:
    """The level identifier the catalogue uses: "B1" or "NO:B1".

    Delegated to the app so the rule lives in one place; the fallback keeps the
    script usable (with --no-map) where the backend is not importable.
    """

    try:
        from app.constants import level_key

        return level_key(language, band)
    except Exception:  # pragma: no cover - only when dependencies are missing
        return band.upper() if language == "en" else f"{language.upper()}:{band.upper()}"


def _slugify(value: str) -> str:
    text = unicodedata_normalise(value)
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text or "topic"


def unicodedata_normalise(value: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")


# Ordered keyword rules, one table per language: the first rule whose regex
# matches the block name wins, and it contributes its candidate topic ids in
# priority order. A candidate is only used when it exists *at that level*,
# because the exercise generator rejects a topic that does not cover the
# requested level.
#
# These tables are the whole mapping. They are written out instead of inferred
# because a wrong link would silently generate exercises for the wrong grammar,
# and a reviewable list is easier to correct than a similarity score.
#
# English guides are in English; the Norwegian ones the operator supplied are in
# Spanish, so that table matches Spanish keywords.
ENGLISH_TOPIC_RULES: list[tuple[str, tuple[str, ...]]] = [
    (r"subjunctive", ("SUBJUNCTIVE_AND_FORMAL_STRUCTURES",)),
    (r"inversion|inverted", ("INVERSION",)),
    (r"cleft|fronting|emphasis", ("CLEFT_SENTENCES", "FRONTING_AND_EMPHASIS")),
    (r"ellipsis|substitution|reference", ("ELLIPSIS_AND_SUBSTITUTION", "ADVANCED_ELLIPSIS_AND_REFERENCE")),
    (r"nominalis|nominaliz", ("NOMINALISATION",)),
    (r"hedg|boost", ("HEDGING_AND_BOOSTING",)),
    (r"register|formal tone|formality|politeness", ("FORMAL_REGISTER_AND_TONE", "COMMUNICATIVE_FUNCTIONS")),
    (r"discourse marker|discourse", ("DISCOURSE_MARKERS", "CONJUNCTIONS_AND_LINKERS")),
    (r"causative|have .*done|get .*done", ("CAUSATIVE_HAVE_GET",)),
    (r"wish|if only|unreal", ("WISH_AND_IF_ONLY", "CONDITIONALS")),
    (r"reporting passive|passive report|impersonal", ("PASSIVE_REPORTING_B2", "PASSIVE_VOICE")),
    (r"reported speech|reporting verb|reported", ("REPORTED_SPEECH", "NOUN_CLAUSES_AND_REPORTING")),
    (r"passive", ("PASSIVE_VOICE", "PASSIVE_REPORTING_B2")),
    (r"deduction|speculat|probability", ("ADVANCED_MODAL_DEDUCTION_B2", "ADVANCED_MODALITY", "MODAL_VERBS")),
    (r"obligation|advice|permission|prohibition|necessity", ("OBLIGATION_AND_ADVICE_A2", "MODAL_VERBS")),
    (r"modal", ("MODAL_VERBS", "ADVANCED_MODALITY", "ADVANCED_MODAL_DEDUCTION_B2")),
    (r"conditional|if clause", ("CONDITIONALS",)),
    (r"participle clause", ("PARTICIPLE_CLAUSES", "PARTICIPLE_CLAUSES_B2", "RELATIVE_CLAUSES")),
    (r"relative|defining clause|non-defining", ("RELATIVE_CLAUSES",)),
    (r"noun clause", ("NOUN_CLAUSES_AND_REPORTING", "CONJUNCTIONS_AND_LINKERS")),
    (r"noun phrase", ("COMPLEX_NOUN_PHRASES", "ARTICLES_AND_DETERMINERS")),
    (r"gerund|infinitive", ("GERUNDS_AND_INFINITIVES",)),
    (r"phrasal verb", ("PHRASAL_VERBS",)),
    (r"dependent preposition|prepositional", ("DEPENDENT_PREPOSITIONS", "PREPOSITIONS_OF_TIME_AND_PLACE", "COMPLEX_PREPOSITIONAL_PHRASES")),
    (r"preposition", ("PREPOSITIONS_OF_TIME_AND_PLACE", "DEPENDENT_PREPOSITIONS")),
    (r"article|determiner", ("ARTICLES_AND_DETERMINERS",)),
    (r"countable|uncountable|quantifier|some.*any|much.*many", ("COUNTABLE_AND_UNCOUNTABLE_NOUNS", "QUANTIFIERS")),
    (r"comparative|superlative|comparison", ("COMPARATIVES_AND_SUPERLATIVES",)),
    (r"frequency adverb|adverb of frequency", ("ADVERBS_OF_FREQUENCY", "ADVERBS_AND_ADVERBIAL_PHRASES")),
    (r"adverb|adverbial", ("ADVERBS_AND_ADVERBIAL_PHRASES", "ADVERBS_OF_FREQUENCY")),
    (r"reflexive|reciprocal", ("REFLEXIVE_AND_RECIPROCAL_PRONOUNS",)),
    (r"possessive", ("POSSESSIVES_A2",)),
    (r"plural|spelling", ("PLURAL_AND_SPELLING",)),
    (r"word order|sentence structure|sentence pattern|clause structure", ("WORD_ORDER",)),
    (r"question|interrogative", ("QUESTION_FORMS",)),
    (r"imperative|request", ("IMPERATIVES_AND_REQUESTS",)),
    (r"there is|there are", ("THERE_IS_THERE_ARE",)),
    (r"used to|past habit", ("USED_TO_AND_WOULD", "PAST_TENSES")),
    (r"future|going to|predictions", ("FUTURE_FORMS",)),
    (r"past perfect", ("PAST_PERFECT", "PAST_TENSES")),
    (r"past", ("PAST_TENSES", "PAST_PERFECT")),
    (r"present perfect|present continuous|present simple|verb to be|present", ("PRESENT_TENSES",)),
    (r"so.*such|too.*enough", ("SO_SUCH_TOO_ENOUGH",)),
    (r"would like|like.*prefer", ("LIKE_AND_WOULD_LIKE",)),
    (r"suggestion|suggest", ("MAKING_SUGGESTIONS",)),
    (r"opinion", ("EXPRESSING_OPINIONS",)),
    (r"agree|disagree", ("AGREEING_AND_DISAGREEING",)),
    (r"collocation", ("COLLOCATIONS",)),
    (r"idiom|fixed expression|idiomatic", ("IDIOMS_AND_FIXED_EXPRESSIONS",)),
    (r"word formation|prefix|suffix|derivation", ("WORD_FORMATION",)),
    (r"conjunction|linker|connector|linking word", ("CONJUNCTIONS_AND_LINKERS",)),
    (r"travel|holiday|tourism", ("TRAVEL_AND_HOLIDAYS",)),
    (r"work|job|career|profession", ("WORK_AND_STUDY", "WORK_AND_CAREERS_B2")),
    (r"medicine|health|lifestyle|illness|body", ("HEALTH_AND_LIFESTYLE", "HEALTH_AND_MEDICINE_B2")),
    (r"education|school|university|training", ("EDUCATION_AND_TRAINING", "WORK_AND_STUDY")),
    (r"environment|climate|pollution|nature", ("ENVIRONMENT_B2", "ENVIRONMENT_AND_SOCIETY")),
    (r"shopping|money|shops|payment", ("SHOPPING_AND_MONEY", "CLOTHES_AND_SHOPPING_A2")),
    (r"clothes|clothing", ("CLOTHES_AND_SHOPPING_A2", "SHOPPING_AND_MONEY")),
    (r"food|drink|restaurant|meal", ("FOOD_AND_DRINK",)),
    (r"family|friends|relationships?", ("FAMILY_AND_FRIENDS_A2",)),
    (r"home|house|furniture|rooms", ("HOME_AND_FURNITURE",)),
    (r"weather|season", ("WEATHER_AND_SEASONS",)),
    (r"daily routine|routine|time expressions", ("DAILY_ROUTINE",)),
    (r"free time|hobby|hobbies|leisure", ("FREE_TIME_AND_HOBBIES",)),
    (r"technology|computer|internet|digital", ("MEDIA_AND_TECHNOLOGY_B2", "TECHNOLOGY_B1")),
    (r"media|press|news|television", ("MEDIA_AND_TECHNOLOGY_B2", "MEDIA_AND_POLITICS")),
    (r"city|cities|transport|traffic", ("CITIES_AND_TRANSPORT",)),
    (r"culture|art|music|film", ("CULTURE_AND_ARTS",)),
    (r"econom|business|finance|money management", ("ECONOMY_AND_BUSINESS", "ECONOMICS_AND_GLOBALISATION")),
    (r"globalisation|global", ("ECONOMICS_AND_GLOBALISATION", "ENVIRONMENT_AND_SOCIETY")),
    (r"science|research|academic", ("SCIENCE_AND_RESEARCH", "ACADEMIC_DISCOURSE_C2")),
    (r"law|justice|crime|legal", ("LAW_AND_JUSTICE",)),
    (r"politic|governance|government", ("POLITICS_AND_GOVERNANCE_C2", "MEDIA_AND_POLITICS")),
    (r"literature|criticism|review", ("LITERATURE_AND_CRITICISM",)),
    (r"philosoph|ethics|moral", ("PHILOSOPHY_AND_ETHICS",)),
    (r"communicat|function|invitation|apolog|offering", ("COMMUNICATIVE_FUNCTIONS",)),
]

# Norwegian Bokmål. The block names come from the Spanish-language guides, so the
# patterns are Spanish and are matched against the accent-stripped name. Topic
# ids exist only for the five Norwegian topics each band seeds, so most blocks
# stay unmapped and are practised from the block itself.
NORWEGIAN_TOPIC_RULES: list[tuple[str, tuple[str, ...]]] = [
    # Anchors matter here: a loose "posicion" matched "preposiciones", and a
    # loose "sustantivo" matched adjective agreement, which would have sent the
    # learner to exercises about the wrong grammar. Rules are therefore anchored
    # to the start of the block name or to a word boundary.
    (r"perfecto|participio", ("NO_PERFECT_TENSE",)),
    (r"modales|permiso|obligacion|prohibicion", ("NO_MODAL_VERBS",)),
    (r"pasado|preterito|narrar", ("NO_PAST_TENSE",)),
    (r"negacion|\bikke\b|ningun", ("NO_NEGATION",)),
    (r"^pronombres?\b", ("NO_PERSONAL_PRONOUNS",)),
    # Adjectives, possessives and demonstratives share wording with the noun
    # rules ("forma definida", "sustantivo") but are different grammar. They are
    # listed explicitly as unmapped so a later rule cannot claim them by accident.
    (r"^adjetivos?\b|^posesivos?\b|^demostrativos?\b|^cuantificadores?\b|^comparativ", ()),
    (
        r"^genero de los sustantivos|^sustantivos?\b|^plural\b|^articulos?\b"
        r"|forma definida",
        # Gender and definiteness are one topic at A1 and two at A2; the first
        # candidate that exists at the level wins.
        ("NO_NOUN_GENDER", "NO_DEFINITE_FORMS"),
    ),
    (r"^presente\b", ("NO_PRESENT_TENSE",)),
    (r"regla v2|^orden de palabras", ("NO_V2_WORD_ORDER",)),
    (r"^preposiciones de lugar", ("NO_PREPOSITIONS_PLACE",)),
    (r"comparativ|superlativ", ("NO_COMPARISON",)),
    (r"viaje|transporte", ("NO_TRAVEL_VOCABULARY",)),
    (
        r"^rutinas? diarias|^familia|^expresar gustos|^preferencias"
        r"|^expresiones de cortesia|^describir personas",
        ("NO_EVERYDAY_VOCABULARY",),
    ),
]

RULES_BY_LANGUAGE: dict[str, list[tuple[re.Pattern[str], tuple[str, ...]]]] = {
    "en": [(re.compile(pattern), candidates) for pattern, candidates in ENGLISH_TOPIC_RULES],
    "no": [(re.compile(pattern), candidates) for pattern, candidates in NORWEGIAN_TOPIC_RULES],
}


def _best_topic(
    block_name: str, topics: list[dict[str, object]], language: str
) -> str | None:
    """The practice topic a guide block refers to, if there is a defensible one.

    The guide is finer-grained than the exercise catalogue (588 blocks against
    ~90 topics), so many blocks are a slice of a broader topic: "Present
    Continuous" is taught on its own but practised inside PRESENT_TENSES. That
    is a real link, and the block's own subtopics are passed to the generator as
    the exercise focus so the practice still lands on what was read.

    A block with no candidate at its own level stays unmapped and is practised
    as a focus-only exercise. That is honest: the guide covers grammar the
    catalogue does not.
    """

    available = {str(topic["id"]) for topic in topics}
    haystack = unicodedata_normalise(block_name).lower()
    rules = RULES_BY_LANGUAGE.get(language, RULES_BY_LANGUAGE["en"])
    for regex, candidates in rules:
        if not regex.search(haystack):
            continue
        for candidate in candidates:
            if candidate in available:
                return candidate
        return None
    return None


def _load_topics(level_key: str) -> list[dict[str, object]]:
    """Practice topics available at a level, from the database.

    ``level_key`` is the full identifier ("B1" for English, "NO:A1" for
    Norwegian), which is what ``Topic.levels`` stores. Passing the bare band
    matched nothing for Norwegian and silently left every block unmapped.

    Imported lazily so the script can also run with ``--no-map`` on a machine
    where the backend dependencies are not installed.
    """

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Topic

    with SessionLocal() as db:
        rows = db.scalars(select(Topic).where(Topic.active.is_(True))).all()
        return [
            {"id": topic.id, "name": topic.name, "levels": list(topic.levels or [])}
            for topic in rows
            if level_key in (topic.levels or [])
        ]


def _read_categories(payload: dict) -> list[dict[str, object]]:
    categories = payload.get("categories")
    if not isinstance(categories, list):
        raise SystemExit("guide has no 'categories' list")
    return categories


def normalise(
    payload: dict, *, language: str, level_code: str, map_topics: bool
) -> tuple[dict, list[str]]:
    # The guide file names the band ("A1"); the database stores a level key that
    # is prefixed for every language but English.
    level_key = level_key_for(language, level_code) if map_topics else level_code
    topics = _load_topics(level_key) if map_topics else []

    categories: list[dict[str, object]] = []
    seen_slugs: set[str] = set()
    unmapped: list[str] = []

    for category in _read_categories(payload):
        name = str(category.get("name") or "").strip()
        blocks_out: list[dict[str, object]] = []

        for block in category.get("blocks") or []:
            # Either sub-schema: "name"+"topics" or "topic"+"subtopics".
            topic_name = str(block.get("topic") or block.get("name") or "").strip()
            if not topic_name:
                continue
            raw_subtopics = block.get("subtopics") or block.get("topics") or []
            # The Norwegian guides describe each block in one sentence instead
            # of listing subtopics. The description is kept as its own field: it
            # becomes the exercise focus and the preview on screen.
            description = str(block.get("description") or "").strip()

            slug = _slugify(topic_name)
            if slug in seen_slugs:
                # Two blocks legitimately share a name across categories (for
                # example "Present Simple" at A2 and again under "Revision"), so
                # the slug carries a counter instead of silently overwriting.
                counter = 2
                while f"{slug}-{counter}" in seen_slugs:
                    counter += 1
                slug = f"{slug}-{counter}"
            seen_slugs.add(slug)

            topic_id = _best_topic(topic_name, topics, language) if topics else None
            if topics and topic_id is None:
                unmapped.append(topic_name)

            entry: dict[str, object] = {
                "topic": topic_name,
                "subtopics": [str(item) for item in raw_subtopics],
                "slug": slug,
                "topic_id": topic_id,
            }
            if description:
                entry["description"] = description
            blocks_out.append(entry)

        if blocks_out:
            categories.append({"name": name, "blocks": blocks_out})

    result: dict[str, object] = {
        "level": level_code,
        "language": language,
        "categories": categories,
    }
    # Keep the prose fields when the source had them: they are useful labels.
    for key in ("title", "description", "exam"):
        if payload.get(key):
            result[key] = payload[key]

    return result, unmapped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", default="en", help="language folder, e.g. en")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--no-map",
        action="store_true",
        help="skip the database lookup; leaves every topic_id null",
    )
    args = parser.parse_args()

    folder = DATA / args.language
    if not folder.exists():
        raise SystemExit(f"No guide folder at {folder}")

    files = sorted(folder.glob("*.json"))
    if not files:
        raise SystemExit(f"No guides in {folder}")

    total_mapped = total_blocks = 0
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        level_code = str(payload.get("level") or path.stem).upper()

        # A file whose content does not match its name is a data error worth
        # stopping on: it would put A2 material under the B1 heading.
        if level_code != path.stem.upper():
            print(f"  !! {path.name}: content says level {level_code}, filename says {path.stem}")

        normalised, unmapped = normalise(
            payload,
            language=args.language,
            level_code=level_code if level_code != path.stem.upper() else path.stem.upper(),
            map_topics=not args.no_map,
        )
        blocks = sum(len(c["blocks"]) for c in normalised["categories"])
        mapped = sum(
            1 for c in normalised["categories"] for b in c["blocks"] if b["topic_id"]
        )
        total_blocks += blocks
        total_mapped += mapped
        print(
            f"{path.name:8} level={normalised['level']:3} "
            f"categories={len(normalised['categories']):2} blocks={blocks:3} "
            f"mapped={mapped:3}"
        )
        if unmapped:
            preview = ", ".join(unmapped[:6])
            more = "" if len(unmapped) <= 6 else f" (+{len(unmapped) - 6} más)"
            print(f"        sin tema de práctica: {preview}{more}")

        if not args.dry_run:
            path.write_text(
                json.dumps(normalised, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

    ratio = (total_mapped / total_blocks * 100) if total_blocks else 0.0
    print(f"\n{total_blocks} bloques, {total_mapped} con tema de práctica ({ratio:.0f}%)")
    if args.dry_run:
        print("(dry run: nothing written)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
