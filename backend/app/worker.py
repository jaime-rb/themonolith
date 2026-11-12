"""Background worker for the transcription queue.

Two ways to run it:

- **inline**: a daemon thread started by the API when
  `CAMBRIDGE_TRANSCRIPTION_WORKER=inline` (the default for a local app).
- **standalone**: `python -m app.worker`, useful to keep the CPU-heavy model out
  of the web process or to run several workers.

Both go through the same `services.transcription.process_one`, so the claim is
atomic and two workers never transcribe the same file.
"""

from __future__ import annotations

import argparse
import logging
import threading

from app.config import get_settings
from app.db import SessionLocal
from app.services.transcription import process_one, requeue_stale
from app.services.whisper_engine import TranscriptionUnavailable, get_engine, set_engine

log = logging.getLogger("cambridge.worker")

DEFAULT_INTERVAL_SECONDS = 2.0


def run_once(session_factory=SessionLocal, *, engine=None) -> bool:
    """Process at most one job. Returns True when a job was handled."""

    with session_factory() as db:
        job = process_one(db, engine=engine)
        if job is None:
            return False
        log.info("job %s -> %s", job.id, job.status)
        return True


def run_forever(
    *,
    interval: float = DEFAULT_INTERVAL_SECONDS,
    engine=None,
    stop_event: threading.Event | None = None,
    session_factory=SessionLocal,
    on_start=None,
) -> None:
    stop_event = stop_event or threading.Event()
    if on_start is not None:
        on_start()

    with session_factory() as db:
        recovered = requeue_stale(db)
        if recovered:
            log.warning("requeued %s job(s) left RUNNING by a previous run", recovered)

    log.info("transcription worker started (interval %.1fs)", interval)
    while not stop_event.is_set():
        try:
            handled = run_once(session_factory, engine=engine)
        except Exception:  # pragma: no cover - defensive loop guard
            log.exception("worker iteration failed")
            handled = False
        if not handled:
            stop_event.wait(interval)
    log.info("transcription worker stopped")


class InlineWorker:
    """Daemon thread wrapper used by the FastAPI lifespan."""

    def __init__(self, interval: float = DEFAULT_INTERVAL_SECONDS) -> None:
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=run_forever,
            kwargs={"interval": self.interval, "stop_event": self._stop},
            name="transcription-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None


def warm_up() -> None:
    """Load the model up front so the first job is not the slow one."""

    try:
        get_engine().warm_up()
        log.info("whisper model ready")
    except TranscriptionUnavailable as exc:
        log.warning("whisper model not available yet: %s", exc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the transcription queue worker.")
    parser.add_argument(
        "--once", action="store_true", help="Process the pending queue and exit"
    )
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_SECONDS)
    parser.add_argument("--model", default=None, help="Override the Whisper model size")
    parser.add_argument("--device", default=None, help="cpu or cuda")
    parser.add_argument("--compute-type", default=None, help="int8, float16, float32…")
    parser.add_argument("--warm-up", action="store_true", help="Load the model first")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()

    if args.model or args.device or args.compute_type:
        from app.services.whisper_engine import WhisperEngine

        set_engine(
            WhisperEngine(
                model_size=args.model or settings.whisper_model_size,
                device=args.device or settings.whisper_device,
                compute_type=args.compute_type or settings.whisper_compute_type,
                beam_size=settings.whisper_beam_size,
                language=settings.whisper_language,
                download_root=settings.whisper_download_root,
            )
        )

    if args.warm_up:
        warm_up()

    if args.once:
        handled = 0
        while run_once():
            handled += 1
        print(f"processed {handled} job(s)")
        return 0

    try:
        run_forever(interval=args.interval)
    except KeyboardInterrupt:
        print("stopped")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
