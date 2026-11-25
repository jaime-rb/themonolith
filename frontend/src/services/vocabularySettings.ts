/**
 * Word-review preferences that belong to the device, not the profile.
 *
 * Auto-advance is a reading-pace question: some learners want the next card the
 * moment they are right, others want to look at the word and its meaning. Like
 * the sound preference, it is stored in `localStorage` because two learners on
 * the same laptop usually share the same screen, not the same taste for speed.
 *
 * The delay is measured in milliseconds here and edited in seconds in Settings.
 * Reading it back per card is deliberately not done: the page reads it once on
 * mount, so a stray storage write cannot change the pace mid-session.
 */

const ENABLED_KEY = "cambridge:vocab-auto-advance";
const DELAY_KEY = "cambridge:vocab-auto-advance-delay";
const HARD_KEY = "cambridge:vocab-hard";

/** 0.5 s: enough to see the tick, short enough not to feel stuck. */
export const DEFAULT_AUTO_ADVANCE_DELAY_MS = 500;

// Below ~0.2 s the tick is a flash; above 5 s the learner may as well press the
// button, so the range is narrow on purpose.
export const MIN_AUTO_ADVANCE_DELAY_MS = 200;
export const MAX_AUTO_ADVANCE_DELAY_MS = 5_000;

/** On by default: the learner asked for the next card after a correct answer. */
export function isVocabAutoAdvanceEnabled(): boolean {
  try {
    return window.localStorage.getItem(ENABLED_KEY) !== "off";
  } catch {
    return true;
  }
}

export function setVocabAutoAdvanceEnabled(enabled: boolean): void {
  try {
    window.localStorage.setItem(ENABLED_KEY, enabled ? "on" : "off");
  } catch {
    // Storage blocked: the toggle still applies until the page is closed.
  }
}

function clamp(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_AUTO_ADVANCE_DELAY_MS;
  return Math.min(MAX_AUTO_ADVANCE_DELAY_MS, Math.max(MIN_AUTO_ADVANCE_DELAY_MS, Math.round(value)));
}

export function vocabAutoAdvanceDelayMs(): number {
  try {
    const raw = window.localStorage.getItem(DELAY_KEY);
    if (raw === null) return DEFAULT_AUTO_ADVANCE_DELAY_MS;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? clamp(parsed) : DEFAULT_AUTO_ADVANCE_DELAY_MS;
  } catch {
    return DEFAULT_AUTO_ADVANCE_DELAY_MS;
  }
}

export function setVocabAutoAdvanceDelayMs(ms: number): void {
  try {
    window.localStorage.setItem(DELAY_KEY, String(clamp(ms)));
  } catch {
    // Nothing to persist to; the value lasts for this page view.
  }
}

/**
 * Hard mode: the wrong options of a gap exercise are plausible, so the answer
 * turns on a collocation, a dependent preposition or a shade of meaning instead
 * of on ruling out absurdities.
 *
 * Off by default. It is a harder exercise, not a better one, and it costs a
 * separate model call per word: the hard sentence is cached beside the standard
 * one rather than replacing it.
 */
export function isVocabHardModeEnabled(): boolean {
  try {
    return window.localStorage.getItem(HARD_KEY) === "on";
  } catch {
    return false;
  }
}

export function setVocabHardModeEnabled(enabled: boolean): void {
  try {
    window.localStorage.setItem(HARD_KEY, enabled ? "on" : "off");
  } catch {
    // Storage blocked: the toggle still applies until the page is closed.
  }
}
