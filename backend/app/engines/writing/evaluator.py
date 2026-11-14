"""Writing evaluation.

The evaluator is deterministic and rule-based. It is **indicative**: it looks
for observable evidence (task coverage, paragraphing, linkers, register,
repetition, likely spelling slips) and reports it. It does not replace a
Cambridge examiner and it must never be presented as an official band.

The interface mirrors what a real LLM evaluator would need, so a provider can
be added later without changing the service or the API.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.constants import level_cefr

CRITERIA_VERSION = "v1"
EVALUATOR_MODEL = "rules-v1"
BAND_LABELS = {
    1: "Well below",
    2: "Weak",
    3: "Adequate",
    4: "Good",
    5: "Strong",
}

# Criteria used per level, matching the exam handbooks.
CRITERIA_BY_LEVEL = {
    "A2": ("Content", "Organisation", "Language"),
    "B1": ("Content", "Communicative Achievement", "Organisation", "Language"),
    "B2": ("Content", "Communicative Achievement", "Organisation", "Language"),
    "C1": ("Content", "Communicative Achievement", "Organisation", "Language"),
    "C2": ("Content", "Communicative Achievement", "Organisation", "Language"),
}

LINKERS = (
    "however",
    "therefore",
    "moreover",
    "furthermore",
    "although",
    "though",
    "whereas",
    "despite",
    "in addition",
    "on the other hand",
    "for example",
    "for instance",
    "as a result",
    "in conclusion",
    "to conclude",
    "on balance",
    "firstly",
    "secondly",
    "finally",
    "in contrast",
    "nevertheless",
    "because",
    "since",
    "so that",
    "in order to",
)

INFORMAL_MARKERS = (
    "gonna",
    "wanna",
    "gotta",
    "stuff",
    "kind of",
    "sort of",
    "a lot of",
    "really",
    "very",
    "totally",
    "super ",
    "cool",
    "awesome",
    "lot of things",
)

CONTRACTIONS = (
    "don't",
    "doesn't",
    "didn't",
    "can't",
    "couldn't",
    "won't",
    "wouldn't",
    "shouldn't",
    "isn't",
    "aren't",
    "wasn't",
    "weren't",
    "haven't",
    "hasn't",
    "hadn't",
    "i'm",
    "you're",
    "we're",
    "they're",
    "it's",
    "that's",
    "there's",
    "let's",
    "i'd",
    "i'll",
    "i've",
    "we'll",
    "you'll",
)

INFORMAL_TO_FORMAL_TASKS = {"ESSAY", "REPORT", "PROPOSAL", "REVIEW"}
GREETING_TASKS = {"EMAIL", "LETTER"}
NARRATIVE_TASKS = {"STORY"}

SPELLING_CHECKS = {
    "alot": "a lot",
    "definately": "definitely",
    "recieve": "receive",
    "seperate": "separate",
    "occured": "occurred",
    "thier": "their",
    "wich": "which",
    "becuase": "because",
    "enviroment": "environment",
    "goverment": "government",
    "acheive": "achieve",
    "neccessary": "necessary",
    "accomodation": "accommodation",
    "responsability": "responsibility",
    "succesful": "successful",
}

STANCE_MARKERS = (
    "i would argue",
    "in my view",
    "it seems to me",
    "i believe",
    "in my opinion",
    "on balance",
    "it is clear that",
    "arguably",
    "there is little doubt",
    "the evidence suggests",
)

PAST_MARKERS = ("was", "were", "had", "went", "saw", "said", "asked", "decided", "arrived")

_WORD_RE = None


def _word_re():
    global _WORD_RE
    if _WORD_RE is None:
        import re

        _WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’-]*")
    return _WORD_RE


def words(text: str) -> list[str]:
    return _word_re().findall(text or "")


def count_words(text: str) -> int:
    return len(words(text))


def _sentences(text: str) -> list[str]:
    import re

    raw = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [sentence.strip() for sentence in raw if sentence.strip()]


def _paragraphs(text: str) -> list[str]:
    import re

    blocks = re.split(r"\n\s*\n|\r\n\s*\r\n", (text or "").strip())
    if len(blocks) == 1:
        blocks = [line for line in (text or "").splitlines() if line.strip()]
    return [block.strip() for block in blocks if block.strip()]


def _clamp_band(value: float) -> float:
    return round(max(1.0, min(5.0, value)) * 2) / 2


def _band_label(band: float) -> str:
    return BAND_LABELS.get(int(round(band)), "Adequate")


def _quote(sentence: str, limit: int = 130) -> str:
    cleaned = " ".join(sentence.split())
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


@dataclass
class CriterionResult:
    criterion: str
    band: float
    label: str
    comment: str
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "criterion": self.criterion,
            "band": self.band,
            "label": self.label,
            "comment": self.comment,
            "evidence": self.evidence,
        }


@dataclass
class Evaluation:
    criteria: list[CriterionResult]
    overall: dict[str, object]
    statistics: dict[str, object]
    provider: str = "heuristic"
    model: str = EVALUATOR_MODEL
    criteria_version: str = CRITERIA_VERSION

    def as_dict(self) -> dict[str, object]:
        return {
            "criteria": [item.as_dict() for item in self.criteria],
            "overall": self.overall,
            "statistics": self.statistics,
            "provider": self.provider,
            "model": self.model,
            "criteria_version": self.criteria_version,
        }


def _analyse(text: str) -> dict[str, object]:
    word_list = words(text)
    lowered = (text or "").lower()
    sentences = _sentences(text)
    paragraphs = _paragraphs(text)

    sentence_lengths = [len(words(sentence)) for sentence in sentences if words(sentence)]
    average_sentence = (
        round(sum(sentence_lengths) / len(sentence_lengths), 1) if sentence_lengths else 0.0
    )
    variance = (
        sum((length - average_sentence) ** 2 for length in sentence_lengths) / len(sentence_lengths)
        if sentence_lengths
        else 0.0
    )
    stdev = round(variance**0.5, 1)

    unique = {word.lower() for word in word_list}
    diversity = round(len(unique) / len(word_list), 3) if word_list else 0.0

    linkers = sorted({linker for linker in LINKERS if linker in lowered})
    contractions = sorted({form for form in CONTRACTIONS if form in lowered})
    informal = sorted({marker.strip() for marker in INFORMAL_MARKERS if marker in lowered})
    spelling = sorted({wrong for wrong in SPELLING_CHECKS if wrong in lowered})
    stance = sorted({marker for marker in STANCE_MARKERS if marker in lowered})
    past = sorted({marker for marker in PAST_MARKERS if f" {marker} " in f" {lowered} "})

    import re

    repeated = sorted(
        {
            match.group(0).lower()
            for match in re.finditer(r"\b(\w+)\s+\1\b", lowered)
            if match.group(0).split()[0] not in {"that", "had", "very"}
        }
    )
    lowercase_pronoun = len(re.findall(r"(?<![A-Za-z'’])i(?![A-Za-z'’])", text or ""))
    capitalized_ratio = 1.0
    if sentences:
        capitalized = sum(1 for sentence in sentences if sentence[:1].isupper())
        capitalized_ratio = round(capitalized / len(sentences), 2)

    return {
        "words": len(word_list),
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
        "average_sentence_words": average_sentence,
        "sentence_length_stdev": stdev,
        "lexical_diversity": diversity,
        "linkers": linkers,
        "contractions": contractions,
        "informal_markers": informal,
        "suspected_spelling": spelling,
        "repeated_words": repeated,
        "lowercase_pronoun": lowercase_pronoun,
        "capitalized_sentence_ratio": capitalized_ratio,
        "stance_markers": stance,
        "past_markers": past,
        "sentences_list": sentences,
        "paragraphs_list": paragraphs,
    }


def _content_criterion(
    stats: dict[str, object], task: dict[str, object], minimum: int, maximum: int
) -> CriterionResult:
    checks = list(task.get("content_checks") or [])
    sentences = stats["sentences_list"]  # type: ignore[assignment]
    lowered_sentences = [sentence.lower() for sentence in sentences]
    matched: list[dict[str, object]] = []
    missing: list[str] = []
    for check in checks:
        needles = [str(item).lower() for item in check.get("any_of", [])]
        hit = next(
            (
                sentence
                for sentence in lowered_sentences
                if any(needle in sentence for needle in needles)
            ),
            None,
        )
        if hit:
            index = lowered_sentences.index(hit)
            matched.append(
                {
                    "id": check["id"],
                    "description": check.get("description", ""),
                    "evidence": _quote(sentences[index]),
                }
            )
        else:
            missing.append(str(check.get("description") or check.get("id")))

    band = 3.0
    total_checks = len(checks)
    if total_checks:
        ratio = len(matched) / total_checks
        band += (ratio - 0.7) * 2.0

    word_count = int(stats["words"])
    if minimum:
        ratio = word_count / minimum
        if ratio < 0.6:
            band -= 1.5
        elif ratio < 0.85:
            band -= 0.8
        elif ratio < 0.95:
            band -= 0.3
    if maximum and word_count > maximum * 1.3:
        band -= 1.2
    elif maximum and word_count > maximum * 1.1:
        band -= 0.6

    comments = []
    if total_checks:
        comments.append(
            f"Covers {len(matched)} of {total_checks} required points."
        )
        if missing:
            comments.append("Not clearly addressed: " + "; ".join(missing) + ".")
    comments.append(
        f"{word_count} words against a {minimum}-{maximum} word target."
        if maximum
        else f"{word_count} words."
    )

    return CriterionResult(
        criterion="Content",
        band=_clamp_band(band),
        label=_band_label(_clamp_band(band)),
        comment=" ".join(comments),
        evidence=list(dict.fromkeys(str(item["evidence"]) for item in matched if item.get("evidence"))),
    )


def _communicative_criterion(
    stats: dict[str, object], task: dict[str, object]
) -> CriterionResult:
    task_type = str(task.get("task_type", "")).upper()
    sentences = stats["sentences_list"]  # type: ignore[assignment]
    paragraphs = stats["paragraphs_list"]  # type: ignore[assignment]
    lowered = " ".join(sentences).lower()
    band = 3.0
    comments: list[str] = []
    evidence: list[str] = []

    if task_type in GREETING_TASKS:
        has_greeting = any(word in lowered[:80] for word in ("hi", "hello", "dear"))
        has_closing = any(
            phrase in lowered[-160:] for phrase in ("see you", "best wishes", "all the best", "bye", "take care", "regards")
        )
        if has_greeting:
            band += 0.5
            comments.append("Opens with a greeting.")
            evidence.append(_quote(paragraphs[0]) if paragraphs else "")
        else:
            band -= 0.5
            comments.append("No clear greeting.")
        if has_closing:
            band += 0.5
            comments.append("Closes appropriately.")
            evidence.append(_quote(paragraphs[-1]) if paragraphs else "")
        else:
            band -= 0.5
            comments.append("No clear closing formula.")

    if task_type in INFORMAL_TO_FORMAL_TASKS:
        contractions = stats["contractions"]  # type: ignore[assignment]
        informal = stats["informal_markers"]  # type: ignore[assignment]
        stance = stats["stance_markers"]  # type: ignore[assignment]
        if len(contractions) >= 2:
            band -= 0.5
            comments.append("Contractions reduce the formal tone: " + ", ".join(contractions[:4]) + ".")
        if informal:
            band -= 0.5
            comments.append("Informal wording: " + ", ".join(informal[:4]) + ".")
        if stance:
            band += 0.5
            comments.append("Signals a clear position or stance.")
            needle = stance[0]
            hit = next((s for s in sentences if needle in s.lower()), None)
            if hit:
                evidence.append(_quote(hit))
        if not comments:
            comments.append("Tone is generally appropriate to the task.")

    if task_type in NARRATIVE_TASKS:
        past = stats["past_markers"]  # type: ignore[assignment]
        if len(past) >= 3:
            band += 0.5
            comments.append("Uses past narrative forms consistently.")
        elif len(past) <= 1:
            band -= 0.5
            comments.append("Few past narrative forms were found.")

    if not comments:
        comments.append("Register is broadly appropriate.")

    return CriterionResult(
        criterion="Communicative Achievement",
        band=_clamp_band(band),
        label=_band_label(_clamp_band(band)),
        comment=" ".join(comments),
        evidence=[item for item in evidence if item],
    )


def _organisation_criterion(stats: dict[str, object], task: dict[str, object]) -> CriterionResult:
    task_type = str(task.get("task_type", "")).upper()
    paragraphs = int(stats["paragraphs"])
    linkers = stats["linkers"]  # type: ignore[assignment]
    stdev = float(stats["sentence_length_stdev"])  # type: ignore[arg-type]
    band = 3.0
    comments: list[str] = []

    if task_type in {"ESSAY", "REPORT", "PROPOSAL", "REVIEW"}:
        if paragraphs >= 4:
            band += 0.5
        elif paragraphs == 3:
            band += 0.2
        elif paragraphs == 2:
            band -= 0.3
        else:
            band -= 0.8
        comments.append(f"{paragraphs} paragraph(s) in a genre that expects several.")
    else:
        if paragraphs >= 2:
            band += 0.3
        else:
            band -= 0.3
        comments.append(f"{paragraphs} paragraph(s).")

    if len(linkers) >= 3:
        band += 0.7
    elif len(linkers) >= 1:
        band += 0.2
    else:
        band -= 0.6
    comments.append(
        "Linkers used: " + ", ".join(linkers[:6]) + "." if linkers else "No clear linking devices found."
    )

    if stdev >= 5:
        band += 0.3
        comments.append("Sentence length varies, which aids readability.")
    elif stdev <= 1.5 and int(stats["sentences"]) >= 4:
        band -= 0.3
        comments.append("Sentences are very similar in length.")

    return CriterionResult(
        criterion="Organisation",
        band=_clamp_band(band),
        label=_band_label(_clamp_band(band)),
        comment=" ".join(comments),
        evidence=[linker for linker in linkers[:3]],
    )


def _language_criterion(stats: dict[str, object]) -> CriterionResult:
    band = 3.0
    comments: list[str] = []
    evidence: list[str] = []

    diversity = float(stats["lexical_diversity"])  # type: ignore[arg-type]
    word_count = int(stats["words"])
    threshold = 0.45 if word_count >= 120 else 0.55
    if diversity >= threshold + 0.08:
        band += 0.6
        comments.append(f"Varied vocabulary (diversity {diversity}).")
    elif diversity < threshold - 0.08:
        band -= 0.5
        comments.append(f"Limited lexical range for this length (diversity {diversity}).")
    else:
        comments.append(f"Adequate lexical range (diversity {diversity}).")

    spelling = stats["suspected_spelling"]  # type: ignore[assignment]
    repeated = stats["repeated_words"]  # type: ignore[assignment]
    lowercase = int(stats["lowercase_pronoun"])  # type: ignore[arg-type]
    capitalized = float(stats["capitalized_sentence_ratio"])  # type: ignore[arg-type]

    issues = 0
    if spelling:
        issues += len(spelling)
        band -= min(1.0, 0.3 * len(spelling))
        comments.append("Likely spelling slips: " + ", ".join(spelling[:4]) + ".")
        hit = next(
            (s for s in stats["sentences_list"] if any(bad in s.lower() for bad in spelling)),  # type: ignore[union-attr]
            None,
        )
        if hit:
            evidence.append(_quote(hit))
    if repeated:
        issues += len(repeated)
        band -= min(0.6, 0.2 * len(repeated))
        comments.append("Repeated words: " + ", ".join(repeated[:4]) + ".")
    if lowercase:
        issues += lowercase
        band -= min(0.6, 0.2 * lowercase)
        comments.append("Lowercase 'i' used as a pronoun.")
    if capitalized < 0.7:
        band -= 0.4
        comments.append("Some sentences do not start with a capital letter.")

    if issues == 0:
        comments.append("No obvious surface errors in the automated checks.")

    return CriterionResult(
        criterion="Language",
        band=_clamp_band(band),
        label=_band_label(_clamp_band(band)),
        comment=" ".join(comments),
        evidence=[item for item in evidence if item],
    )


def evaluate_writing(
    *,
    text: str,
    task: dict[str, object],
    level: str,
) -> Evaluation:
    """Evaluate a text against the task and level criteria."""

    stats = _analyse(text)
    minimum = int(task.get("min_words") or 0)
    maximum = int(task.get("max_words") or 0)

    criteria_names = list(criteria_for_level(level, task))
    results: list[CriterionResult] = []
    for name in criteria_names:
        if name == "Content":
            results.append(_content_criterion(stats, task, minimum, maximum))
        elif name == "Communicative Achievement":
            results.append(_communicative_criterion(stats, task))
        elif name == "Organisation":
            results.append(_organisation_criterion(stats, task))
        elif name == "Language":
            results.append(_language_criterion(stats))

    mean_band = round(sum(item.band for item in results) / len(results), 2) if results else 0.0
    sorted_results = sorted(results, key=lambda item: item.band)
    weakest = sorted_results[0] if sorted_results else None
    strongest = sorted_results[-1] if sorted_results else None

    word_count = int(stats["words"])
    if minimum and word_count < minimum * 0.85:
        length_note = f"Under length: {word_count} words against a {minimum}-word minimum."
    elif maximum and word_count > maximum * 1.1:
        length_note = f"Over length: {word_count} words against a {maximum}-word maximum."
    else:
        length_note = f"Length is within the expected range ({word_count} words)."

    improvements = []
    if weakest is not None:
        improvements.append(f"{weakest.criterion}: {weakest.comment}")

    overall = {
        "band": mean_band,
        "label": _band_label(mean_band),
        "summary": (
            f"Indicative band {mean_band} of 5 across {len(results)} criteria. "
            f"{length_note}"
        ),
        "strength": strongest.criterion if strongest else None,
        "weakest": weakest.criterion if weakest else None,
        "improvements": improvements,
        "confidence": "low",
        "disclaimer": (
            "Automated, rule-based evaluation. It reports observable features only and is "
            "not an official Cambridge score."
        ),
    }

    statistics = {key: value for key, value in stats.items() if not key.endswith("_list")}
    statistics["words"] = word_count
    statistics["min_words"] = minimum
    statistics["max_words"] = maximum

    return Evaluation(criteria=results, overall=overall, statistics=statistics)


def criteria_for_level(level: str, task: dict[str, object]) -> tuple[str, ...]:
    declared = tuple(str(item) for item in (task.get("criteria") or []))
    if declared:
        return declared
    # Look up by CEFR band: a language-prefixed key like "NO:B1" must find the
    # B1 criteria rather than fall through to the default.
    return CRITERIA_BY_LEVEL.get(level_cefr(level), CRITERIA_BY_LEVEL["B1"])
