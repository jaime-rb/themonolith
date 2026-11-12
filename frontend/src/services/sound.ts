/**
 * Short sounds for answer feedback.
 *
 * Two clips only: right and wrong. They are deliberately separate from the
 * listening audio, which needs metering and a play limit; these are interface
 * feedback and must never get in the way of the answer itself.
 *
 * Three rules the rest of the app relies on:
 *
 * 1. **Silence on failure.** A browser that blocks autoplay, a missing file or a
 *    decoder error must never surface as an application error. Grading has
 *    already happened; the sound is decoration.
 * 2. **One sound per submission.** A ten-item paper is one verdict, not ten
 *    overlapping clips.
 * 3. **The learner can turn it off.** The preference is local, like the draft
 *    answers, because it is about this device, not this profile.
 */

const STORAGE_KEY = "cambridge:sound";
const VOLUME = 0.55;

export type SoundKind = "correct" | "incorrect";

const SOURCES: Record<SoundKind, string> = {
  correct: "/sounds/correct.mp3",
  incorrect: "/sounds/incorrect.mp3",
};

const cache = new Map<SoundKind, HTMLAudioElement>();

/** Sound is on unless this device said otherwise. */
export function isSoundEnabled(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) !== "off";
  } catch {
    // Private mode or a blocked storage API: default to the friendlier answer
    // rather than throwing during render.
    return true;
  }
}

export function setSoundEnabled(enabled: boolean): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, enabled ? "on" : "off");
  } catch {
    // Nothing to persist to; the toggle still works for this page view.
  }
}

function element(kind: SoundKind): HTMLAudioElement {
  const existing = cache.get(kind);
  if (existing) return existing;

  const audio = new Audio(SOURCES[kind]);
  audio.preload = "auto";
  audio.volume = VOLUME;
  cache.set(kind, audio);
  return audio;
}

/** Fetch both clips so the first verdict is not delayed by the download. */
export function preloadSounds(): void {
  if (typeof Audio === "undefined") return;
  for (const kind of Object.keys(SOURCES) as SoundKind[]) {
    const audio = element(kind);
    if (audio.readyState === 0) audio.load();
  }
}

export function playSound(kind: SoundKind): void {
  if (typeof Audio === "undefined" || !isSoundEnabled()) return;

  const audio = element(kind);
  try {
    // Replaying from the start means two quick answers do not queue up behind
    // an unfinished clip.
    audio.currentTime = 0;
  } catch {
    // Some browsers refuse to seek before metadata has loaded; playing from
    // wherever it is beats not playing at all.
  }
  // `play()` rejects when autoplay is blocked or the file is missing, and an
  // unhandled rejection would show up as a console error the learner cannot act
  // on. The clip is decoration, so failing quietly is the correct behaviour.
  void audio.play().catch(() => undefined);
}

/**
 * One sound for a whole submission.
 *
 * A single-item answer is exactly right or wrong, so the clip matches it. A
 * paper with ten items cannot be both, and firing ten clips in a row would
 * describe nothing the summary on screen does not already say: the verdict is
 * "more right than wrong" or not. Getting 9 of 10 right should not buzz like
 * getting none.
 */
export function playOutcome(results: ReadonlyArray<{ is_correct: boolean }>): void {
  if (results.length === 0) return;
  const correct = results.filter((row) => row.is_correct).length;
  playSound(correct * 2 > results.length ? "correct" : "incorrect");
}
