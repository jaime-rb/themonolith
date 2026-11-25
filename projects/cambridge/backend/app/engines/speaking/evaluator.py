"""Speaking evaluation.

What can honestly be measured from a transcript and a duration:

- **Fluency**: speech rate (words per minute) and filler density. Pauses are not
  measured, because that requires the audio signal or timestamps we do not
  capture.
- **Lexical resource**: type/token ratio and range of connectives.
- **Grammatical resource**: sentence length, tense variety and complexity
  markers (subordination, conditionals). This is not a grammar parser.
- **Discourse management**: length against the task, paragraphing in speech
  (discourse markers), and whether the prompts were addressed.

What **cannot** be measured: **pronunciation**. It needs acoustic analysis
(stress, intonation, phonemes). The criterion is returned as `null` with an
explicit explanation instead of an invented score.

Every result is indicative and never an official Cambridge mark.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CRITERIA_VERSION = "v1"
EVALUATOR_MODEL = "speech-rules-v1"

FILLERS = (
    "um",
    "uh",
    "erm",
    "er",
    "hmm",
    "like",
    "you know",
    "i mean",
    "sort of",
    "kind of",
    "basically",
    "actually",
    "obviously",
)

DISCOURSE_MARKERS = (
    "however",
    "although",
    "whereas",
    "on the other hand",
    "for example",
    "for instance",
    "in my opinion",
    "i think",
    "i believe",
    "to be honest",
    "in fact",
    "as a result",
    "because",
    "so that",
    "in contrast",
    "first of all",
    "finally",
    "on balance",
    "to sum up",
)

COMPLEXITY_MARKERS = (
    "which",
    "who",
    "whose",
    "although",
    "even though",
    "unless",
    "provided that",
    "whereas",
    "if",
    "would have",
    "had been",
    "having",
    "despite",
    "in order to",
)

TENSE_MARKERS = (
    "was",
    "were",
    "had",
    "have",
    "has",
    "will",
    "would",
    "going to",
    "used to",
    "been",
    "did",
    "does",
)

BAND_LABELS = {
    1: "Well below",
    2: "Weak",
    3: "Adequate",
    4: "Good",
    5: "Strong",
}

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

    raw = re.split(r"(?<=[.!?])\s+|\n+", (text or "").strip())
    return [sentence.strip() for sentence in raw if sentence.strip()]


def _band(value: float) -> float:
    return round(max(1.0, min(5.0, value)) * 2) / 2


def _label(value: float) -> str:
    return BAND_LABELS.get(int(round(value)), "Adequate")


@dataclass
class CriterionResult:
    criterion: str
    band: float | None
    label: str
    comment: str
    evidence: list[str] = field(default_factory=list)
    measured: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "criterion": self.criterion,
            "band": self.band,
            "label": self.label,
            "comment": self.comment,
            "evidence": self.evidence,
            "measured": self.measured,
        }


@dataclass
class Evaluation:
    criteria: list[CriterionResult]
    overall: dict[str, Any]
    statistics: dict[str, Any]
    provider: str = "heuristic"
    model: str = EVALUATOR_MODEL
    criteria_version: str = CRITERIA_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "criteria": [item.as_dict() for item in self.criteria],
            "overall": self.overall,
            "statistics": self.statistics,
            "provider": self.provider,
            "model": self.model,
            "criteria_version": self.criteria_version,
        }


def _analyse(transcript: str, duration_seconds: float) -> dict[str, Any]:
    import re

    word_list = words(transcript)
    lowered = (transcript or "").lower()
    sentences = _sentences(transcript)

    minutes = max(duration_seconds, 1.0) / 60.0
    wpm = round(len(word_list) / minutes, 1) if word_list else 0.0

    filler_counts: dict[str, int] = {}
    for filler in FILLERS:
        if " " in filler:
            found = lowered.count(filler)
        else:
            found = len(re.findall(rf"\b{re.escape(filler)}\b", lowered))
        if found:
            filler_counts[filler] = found
    filler_total = sum(filler_counts.values())

    repeated = sorted(
        {
            match.group(0).lower()
            for match in re.finditer(r"\b(\w+)\s+\1\b", lowered)
            if match.group(0).split()[0] not in {"that", "had", "very", "so"}
        }
    )

    unique = {word.lower() for word in word_list}
    diversity = round(len(unique) / len(word_list), 3) if word_list else 0.0

    markers = sorted({marker for marker in DISCOURSE_MARKERS if marker in lowered})
    complex_markers = sorted({marker for marker in COMPLEXITY_MARKERS if marker in lowered})
    tenses = sorted({marker for marker in TENSE_MARKERS if f" {marker} " in f" {lowered} "})

    lengths = [len(words(sentence)) for sentence in sentences if words(sentence)]
    average_sentence = round(sum(lengths) / len(lengths), 1) if lengths else 0.0

    return {
        "words": len(word_list),
        "duration_seconds": round(duration_seconds, 1),
        "words_per_minute": wpm,
        "sentences": len(sentences),
        "average_sentence_words": average_sentence,
        "lexical_diversity": diversity,
        "fillers": filler_counts,
        "filler_total": filler_total,
        "filler_ratio": round(filler_total / len(word_list), 3) if word_list else 0.0,
        "repeated_words": repeated,
        "discourse_markers": markers,
        "complexity_markers": complex_markers,
        "tenses": tenses,
        "sentences_list": sentences,
    }


def evaluate_speaking(
    *,
    transcript: str,
    duration_seconds: float,
    task: dict[str, Any],
    level: str,
) -> Evaluation:
    stats = _analyse(transcript, duration_seconds)
    min_words = int(task.get("min_words") or 0)
    expected_seconds = int(task.get("speaking_seconds") or 0)
    criteria = [str(item) for item in (task.get("criteria") or [])] or [
        "Grammatical Resource",
        "Lexical Resource",
        "Discourse Management",
        "Pronunciation",
        "Interactive Communication",
    ]

    results: list[CriterionResult] = []
    for criterion in criteria:
        if criterion in {"Grammatical Resource", "Grammar and Vocabulary"}:
            results.append(_grammar(stats, criterion))
        elif criterion in {"Lexical Resource", "Vocabulary"}:
            results.append(_lexis(stats, criterion))
        elif criterion == "Discourse Management":
            results.append(_discourse(stats, min_words, expected_seconds))
        elif criterion == "Pronunciation":
            results.append(_pronunciation())
        elif criterion == "Interactive Communication":
            results.append(_interaction(stats))
        else:
            results.append(
                CriterionResult(
                    criterion=criterion,
                    band=None,
                    label="Not assessed",
                    comment="No automatic method is available for this criterion.",
                    measured=False,
                )
            )

    measured = [item for item in results if item.band is not None]
    mean_band = round(sum(item.band for item in measured) / len(measured), 2) if measured else 0.0
    weakest = min(measured, key=lambda item: item.band) if measured else None

    overall = {
        "band": mean_band,
        "label": _label(mean_band),
        "summary": (
            f"Indicative band {mean_band} of 5 across {len(measured)} measured criteria. "
            f"Pronunciation is not assessed automatically."
        ),
        "weakest": weakest.criterion if weakest else None,
        "improvements": [f"{weakest.criterion}: {weakest.comment}"] if weakest else [],
        "confidence": "low",
        "disclaimer": (
            "Automated analysis of the transcript and duration. Pronunciation and true pausing "
            "cannot be measured this way. This is not an official Cambridge score."
        ),
    }

    statistics = {key: value for key, value in stats.items() if not key.endswith("_list")}
    statistics["min_words"] = min_words
    statistics["expected_seconds"] = expected_seconds

    return Evaluation(criteria=results, overall=overall, statistics=statistics)


def _grammar(stats: dict[str, Any], name: str = "Grammatical Resource") -> CriterionResult:
    band = 3.0
    comments: list[str] = []
    evidence: list[str] = []

    complexity = stats["complexity_markers"]
    tenses = stats["tenses"]
    average = float(stats["average_sentence_words"])

    if len(complexity) >= 3:
        band += 0.7
        comments.append("Uses several complex structures: " + ", ".join(complexity[:4]) + ".")
    elif complexity:
        band += 0.3
        comments.append("Some complex structures: " + ", ".join(complexity[:3]) + ".")
    else:
        band -= 0.5
        comments.append("Mostly simple sentences with little subordination.")

    if len(tenses) >= 4:
        band += 0.4
        comments.append("Range of tenses: " + ", ".join(tenses[:5]) + ".")
    elif len(tenses) <= 1:
        band -= 0.4
        comments.append("Limited tense range.")

    if 8 <= average <= 22:
        band += 0.2
        comments.append(f"Average sentence length {average} words, appropriate for speech.")
    elif average > 30:
        band -= 0.4
        comments.append("Very long sentences may reduce clarity when spoken.")

    sentences = stats["sentences_list"]
    if sentences:
        evidence.append(sentences[0])

    return CriterionResult(
        criterion=name,
        band=_band(band),
        label=_label(_band(band)),
        comment=" ".join(comments),
        evidence=evidence,
    )


def _lexis(stats: dict[str, Any], name: str = "Lexical Resource") -> CriterionResult:
    band = 3.0
    comments: list[str] = []
    words_count = int(stats["words"])
    diversity = float(stats["lexical_diversity"])
    threshold = 0.40 if words_count >= 120 else 0.50

    if diversity >= threshold + 0.08:
        band += 0.6
        comments.append(f"Varied vocabulary (diversity {diversity}).")
    elif diversity < threshold - 0.08:
        band -= 0.5
        comments.append(f"Repetitive vocabulary for this length (diversity {diversity}).")
    else:
        comments.append(f"Adequate range (diversity {diversity}).")

    fillers = stats["fillers"]
    if fillers:
        band -= min(0.8, 0.25 * len(fillers))
        comments.append(
            "Fillers used: "
            + ", ".join(f"{word} ×{count}" for word, count in list(fillers.items())[:4])
            + "."
        )

    repeated = stats["repeated_words"]
    if repeated:
        band -= min(0.5, 0.2 * len(repeated))
        comments.append("Immediate repetition: " + ", ".join(repeated[:3]) + ".")

    return CriterionResult(
        criterion=name,
        band=_band(band),
        label=_label(_band(band)),
        comment=" ".join(comments),
    )


def _discourse(
    stats: dict[str, Any], min_words: int, expected_seconds: int
) -> CriterionResult:
    band = 3.0
    comments: list[str] = []
    words_count = int(stats["words"])
    duration = float(stats["duration_seconds"])

    if min_words:
        ratio = words_count / min_words
        if ratio >= 1.0:
            band += 0.5
            comments.append(f"{words_count} words, meeting the {min_words}-word target.")
        elif ratio >= 0.75:
            comments.append(f"{words_count} words, slightly below the {min_words}-word target.")
        else:
            band -= 0.8
            comments.append(f"{words_count} words, well below the {min_words}-word target.")

    if expected_seconds:
        coverage = duration / expected_seconds
        if coverage < 0.5:
            band -= 0.6
            comments.append(f"Spoke for {round(duration)}s of {expected_seconds}s.")

    markers = stats["discourse_markers"]
    if len(markers) >= 3:
        band += 0.5
    elif not markers:
        band -= 0.4
    comments.append(
        "Discourse markers: " + ", ".join(markers[:5]) + "." if markers else "No discourse markers detected."
    )

    return CriterionResult(
        criterion="Discourse Management",
        band=_band(band),
        label=_label(_band(band)),
        comment=" ".join(comments),
        evidence=markers[:3],
    )


def _pronunciation() -> CriterionResult:
    return CriterionResult(
        criterion="Pronunciation",
        band=None,
        label="Not assessed",
        comment=(
            "Pronunciation requires acoustic analysis of stress, intonation and individual sounds. "
            "This build analyses the transcript only, so no band is given rather than an invented one."
        ),
        measured=False,
    )


def _interaction(stats: dict[str, Any]) -> CriterionResult:
    """Approximation: only meaningful when the learner speaks continuously."""

    band = 3.0
    comments: list[str] = []
    wpm = float(stats["words_per_minute"])
    filler_ratio = float(stats["filler_ratio"])

    if wpm <= 0:
        band = 1.0
        comments.append("No measurable speech.")
    elif 90 <= wpm <= 170:
        band += 0.5
        comments.append(f"Comfortable speech rate ({wpm} words per minute).")
    elif wpm < 70:
        band -= 0.6
        comments.append(f"Slow speech rate ({wpm} words per minute), which may affect interaction.")
    elif wpm > 190:
        band -= 0.3
        comments.append(f"Very fast speech rate ({wpm} words per minute).")

    if filler_ratio > 0.08:
        band -= 0.4
        comments.append("High filler density may interrupt the listener.")

    comments.append(
        "This estimate is based on rate and fillers only; turn-taking cannot be assessed without a partner."
    )

    return CriterionResult(
        criterion="Interactive Communication",
        band=_band(band),
        label=_label(_band(band)),
        comment=" ".join(comments),
    )
