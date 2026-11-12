"""Local speech-to-text with faster-whisper.

Everything runs on this machine: CTranslate2 on CPU with int8 weights, no torch,
no API key and no audio leaving the disk. The model is loaded lazily the first
time a job runs, because loading costs a few seconds and most sessions never
transcribe anything.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from app.config import Settings, get_settings


class TranscriptionUnavailable(Exception):
    """The engine cannot run: missing dependency, missing model weights, bad file."""

    def __init__(self, message: str, *, code: str = "transcription_unavailable") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str

    def as_dict(self) -> dict[str, Any]:
        return {"start": round(self.start, 2), "end": round(self.end, 2), "text": self.text}


@dataclass
class TranscriptResult:
    text: str
    language: str | None
    duration_seconds: float | None
    segments: list[TranscriptSegment] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "language": self.language,
            "duration_seconds": self.duration_seconds,
            "segments": [segment.as_dict() for segment in self.segments],
        }


class WhisperEngine:
    """faster-whisper wrapper with a lazily created, process-wide model."""

    name = "faster-whisper"

    def __init__(
        self,
        *,
        model_size: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        beam_size: int = 5,
        language: str | None = None,
        download_root: Path | None = None,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.beam_size = beam_size
        self.language = language
        self.download_root = download_root
        self._model = None
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: Settings) -> "WhisperEngine":
        return cls(
            model_size=settings.whisper_model_size,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
            beam_size=settings.whisper_beam_size,
            language=settings.whisper_language,
            download_root=settings.whisper_download_root,
        )

    def _load(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # pragma: no cover - depends on install
                raise TranscriptionUnavailable(
                    "faster-whisper is not installed. Run: pip install faster-whisper",
                    code="engine_missing",
                ) from exc
            try:
                self._model = WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                    download_root=str(self.download_root) if self.download_root else None,
                )
            except Exception as exc:  # model download or CTranslate2 failure
                raise TranscriptionUnavailable(
                    "Could not load the Whisper model "
                    f"'{self.model_size}' ({type(exc).__name__}: {exc}). The first run "
                    "downloads the weights, so this needs network access once.",
                    code="model_unavailable",
                ) from exc
        return self._model

    def warm_up(self) -> None:
        """Load the model now, so the first job is not penalised."""

        self._load()

    def transcribe(
        self,
        path: Path,
        *,
        language: str | None = None,
        on_progress=None,
    ) -> TranscriptResult:
        if not path.is_file():
            raise TranscriptionUnavailable(
                f"Audio file '{path.name}' is not on disk.", code="missing_audio"
            )
        model = self._load()
        chosen_language = (language or self.language) or None
        try:
            segments, info = model.transcribe(
                str(path),
                language=chosen_language,
                beam_size=self.beam_size,
                vad_filter=True,
                word_timestamps=False,
            )
            total = float(getattr(info, "duration", 0.0) or 0.0)
            collected: list[TranscriptSegment] = []
            for segment in segments:
                text = str(getattr(segment, "text", "")).strip()
                if text:
                    collected.append(
                        TranscriptSegment(
                            start=float(getattr(segment, "start", 0.0) or 0.0),
                            end=float(getattr(segment, "end", 0.0) or 0.0),
                            text=text,
                        )
                    )
                if on_progress is not None and total > 0:
                    seen = min(float(getattr(segment, "end", 0.0) or 0.0), total)
                    on_progress(round(min(seen / total, 0.99), 3))
        except TranscriptionUnavailable:
            raise
        except Exception as exc:
            raise TranscriptionUnavailable(
                f"Whisper could not process this file ({type(exc).__name__}: {exc}).",
                code="transcription_failed",
            ) from exc

        text = " ".join(segment.text for segment in collected).strip()
        detected = getattr(info, "language", None) or chosen_language
        duration = total or (collected[-1].end if collected else None)
        if not text:
            raise TranscriptionUnavailable(
                "No speech was detected in this recording. Check that the file has "
                "audible speech and not only music or silence.",
                code="empty_transcript",
            )
        return TranscriptResult(
            text=text,
            language=str(detected) if detected else None,
            duration_seconds=duration,
            segments=collected,
        )

    def info(self) -> dict[str, Any]:
        return {
            "engine": self.name,
            "model_size": self.model_size,
            "device": self.device,
            "compute_type": self.compute_type,
            "beam_size": self.beam_size,
            "loaded": self._model is not None,
        }


_engine: WhisperEngine | None = None
_engine_lock = threading.Lock()


def get_engine() -> WhisperEngine:
    """Process-wide engine; the model is too expensive to build per request."""

    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = WhisperEngine.from_settings(get_settings())
    return _engine


def set_engine(engine: WhisperEngine | None) -> None:
    """Replace the engine, used by the worker CLI and by tests."""

    global _engine
    with _engine_lock:
        _engine = engine


def iter_progress(values: list[float]) -> Iterator[float]:  # pragma: no cover - helper
    yield from values
