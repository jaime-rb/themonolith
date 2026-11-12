import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { playSound } from "../../services/sound";
import type { VocabularyStats, VocabularyWord } from "../../types";

const STATUS_TONE: Record<VocabularyWord["status"], "neutral" | "info" | "success"> = {
  new: "neutral",
  learning: "info",
  known: "success",
};

const STATUS_LABEL: Record<VocabularyWord["status"], string> = {
  new: "New",
  learning: "Learning",
  known: "Known",
};

/** In CEFR order, so a selection reads as a range however it was clicked. */
const ALL_LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"] as const;
const LEVELS_KEY = "cambridge:vocab-levels";

/** The levels this device reviewed last time, if they are still meaningful. */
function storedLevels(): string[] | null {
  try {
    const raw = window.localStorage.getItem(LEVELS_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return null;
    const kept = parsed.filter(
      (value): value is string =>
        typeof value === "string" && (ALL_LEVELS as readonly string[]).includes(value),
    );
    return kept.length > 0 ? kept : null;
  } catch {
    return null;
  }
}

function storeLevels(levels: string[]): void {
  try {
    window.localStorage.setItem(LEVELS_KEY, JSON.stringify(levels));
  } catch {
    // Storage can be unavailable; the selection then simply does not survive.
  }
}

/**
 * Vocabulary review.
 *
 * The card hides the meaning until the learner commits to an answer, because
 * seeing it first turns recall into recognition. Grading is three-way: "known"
 * and "forgot" drive the shared scheduler, while "unsure" schedules a short
 * interval without counting a lapse or a miss.
 *
 * The levels reviewed here are the learner's choice and are independent of the
 * practice level in the header: a session can mix B1, B2 and C1. The selection
 * is remembered on this device, so finishing a session and starting the next one
 * does not throw away the levels you just picked; changing the header level
 * resets it to that level alone.
 *
 * The meaning of a word is written by the configured model only when the learner
 * says they do not know it, and it is stored on the word, so saying so twice
 * about the same word costs nothing the second time.
 */
export function VocabularyPage() {
  const { level } = useLevel();
  const [levels, setLevels] = useState<string[]>(() => storedLevels() ?? [level]);
  // Only a deliberate header change resets the selection. Comparing against the
  // previous value keeps the restored selection from being wiped on mount.
  const headerLevel = useRef(level);
  useEffect(() => {
    if (headerLevel.current === level) return;
    headerLevel.current = level;
    setLevels([level]);
    storeLevels([level]);
  }, [level]);

  const selectionKey = levels.join(",");
  const selectedLevels = useMemo(() => selectionKey.split(","), [selectionKey]);

  // Counts for every level, fetched once: the total for a selection is then a
  // sum in the browser, so clicking a level updates the number immediately
  // instead of after another request.
  const countsState = useAsync(() => api.vocabularyLevelCounts(), []);
  const countByLevel = useMemo(() => {
    const map = new Map<string, number>();
    for (const entry of countsState.data ?? []) map.set(entry.level, entry.count);
    return map;
  }, [countsState.data]);
  const selectedTotal = useMemo(
    () => levels.reduce((sum, level) => sum + (countByLevel.get(level) ?? 0), 0),
    [levels, countByLevel],
  );

  const statsState = useAsync(
    () => api.vocabularyStats(selectedLevels),
    [selectionKey],
  );
  const [cards, setCards] = useState<VocabularyWord[]>([]);
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);
  const [sessionKey, setSessionKey] = useState(0);
  // Meanings already asked for in this session, so a second reveal of the same
  // word does not spend a second model call.
  const requested = useRef<Set<number>>(new Set());

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setFinished(false);
    setIndex(0);
    setRevealed(false);
    requested.current.clear();
    try {
      const session = await api.vocabularySession(selectedLevels);
      setCards(session.cards);
      if (session.cards.length === 0) setFinished(true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load words");
    } finally {
      setLoading(false);
    }
  }, [selectedLevels]);

  useEffect(() => {
    void load();
  }, [load, sessionKey]);

  const current = cards[index] ?? null;

  async function grade(result: "known" | "forgot" | "unsure") {
    if (!current) return;
    setBusy(true);
    try {
      await api.reviewWord(current.id, result);
      // "Not sure" is not a verdict, so it gets no sound: the two clips mean
      // "you knew it" and "you did not", and neither is what it says.
      if (result !== "unsure") playSound(result === "known" ? "correct" : "incorrect");
      // The counters live outside the card, so they must not lag one review
      // behind what the learner just did.
      statsState.reload();
      advance();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save the review");
    } finally {
      setBusy(false);
    }
  }

  async function dismiss() {
    if (!current) return;
    setBusy(true);
    try {
      await api.dismissWord(current.id);
      // "I already know it" is a positive verdict, so it gets the same sound as
      // "Knew it" rather than staying silent.
      playSound("correct");
      statsState.reload();
      advance();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not skip the word");
    } finally {
      setBusy(false);
    }
  }

  /**
   * The learner does not know the word, so show the meaning.
   *
   * This is the only moment a model is called: a word whose meaning is already
   * stored is shown for free, and one written here is stored for the next time.
   */
  async function reveal() {
    const card = current;
    if (!card) return;
    setRevealed(true);
    setError(null);
    // Saying you do not know it is a verdict too, so it sounds wrong even though
    // the meaning is about to appear.
    playSound("incorrect");
    if (card.definition || requested.current.has(card.id)) return;

    requested.current.add(card.id);
    setPending((ids) => [...ids, card.id]);
    try {
      const updated = await api.defineWord(card.id);
      setCards((rows) => rows.map((row) => (row.id === updated.id ? updated : row)));
    } catch (caught) {
      // A failed request should be retryable, so do not remember it as done.
      requested.current.delete(card.id);
      setError(
        caught instanceof Error ? caught.message : "Could not get the meaning of this word",
      );
    } finally {
      setPending((ids) => ids.filter((id) => id !== card.id));
    }
  }

  function toggleLevel(option: string) {
    setLevels((current) => {
      if (current.includes(option)) {
        // One level always stays selected: an empty session would look broken.
        return current.length === 1 ? current : current.filter((value) => value !== option);
      }
      return ALL_LEVELS.filter((value) => current.includes(value) || value === option);
    });
  }

  // Keep the device's choice in step with the screen, so the next session and
  // the next visit both start from it.
  useEffect(() => {
    storeLevels(levels);
  }, [levels]);

  function advance() {
    setRevealed(false);
    setError(null);
    if (index + 1 >= cards.length) {
      setFinished(true);
      statsState.reload();
    } else {
      setIndex(index + 1);
    }
  }

  const progress = useMemo(
    () => (cards.length ? Math.round(((index + (finished ? 1 : 0)) / cards.length) * 100) : 0),
    [cards.length, index, finished],
  );

  if (statsState.loading && !statsState.data) return <Loading label="Loading vocabulary…" />;

  const stats: VocabularyStats | null | undefined = statsState.data;

  return (
    <div className="stack">
      <PageHeader
        title="Vocabulary"
        subtitle="Words from the imported list, reviewed with the same spaced-repetition schedule as the topics."
        actions={
          <button
            type="button"
            className="button button--secondary"
            onClick={() => setSessionKey((value) => value + 1)}
          >
            New session
          </button>
        }
      />

      {error && <ErrorPanel message={error} />}

      <section className="panel vocab-levels" aria-label="Levels to review">
        <div className="vocab-levels__head">
          <div>
            <span className="vocab-stats__label">Levels to review</span>
            <p className="muted vocab-levels__hint">
              {levels.length === 1
                ? `Only ${levels[0]}. Add another level to mix them in the same session.`
                : `${levels.length} levels mixed in this session.`}
            </p>
          </div>
          <div className="vocab-levels__total">
            <span className="vocab-levels__total-value">
              {countsState.loading && !countsState.data
                ? "…"
                : selectedTotal.toLocaleString("en-GB")}
            </span>
            <span className="vocab-levels__total-label">
              {selectedTotal === 1 ? "word in total" : "words in total"}
            </span>
          </div>
        </div>
        <div className="chip-row">
          {ALL_LEVELS.map((option) => {
            const active = levels.includes(option);
            const count = countByLevel.get(option);
            return (
              <button
                key={option}
                type="button"
                className={active ? "chip chip--on" : "chip"}
                aria-pressed={active}
                onClick={() => toggleLevel(option)}
                title={
                  count === undefined
                    ? undefined
                    : `${count.toLocaleString("en-GB")} words at ${option}`
                }
              >
                {option}
                {count !== undefined && (
                  <span className="chip__count">{count.toLocaleString("en-GB")}</span>
                )}
              </button>
            );
          })}
        </div>
      </section>

      {stats && (
        <section className="vocab-stats">
          <div>
            <span className="vocab-stats__label">Due now</span>
            <strong>{stats.due_now}</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Learning</span>
            <strong>{stats.learning}</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Known</span>
            <strong>{stats.known}</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Coverage</span>
            <strong>{stats.coverage}%</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Accuracy</span>
            <strong>{stats.accuracy === null ? "—" : `${stats.accuracy}%`}</strong>
          </div>
        </section>
      )}

      {stats && (
        <p className="muted">
          Accuracy counts the words you judged: &quot;I already know it&quot; and &quot;Knew
          it&quot; count as known, &quot;Forgot&quot; counts as not known, and &quot;Not
          sure&quot; is left out of the figure because it is not a verdict.
          {stats.accuracy === null && " It stays empty until you judge one."}
        </p>
      )}

      {stats && stats.total_words === 0 && (
        <section className="panel">
          <EmptyState title="No words imported yet" />
          <p className="muted">Import a word list you are allowed to use:</p>
          <pre className="code-block">
            {".venv/bin/python scripts/import_wordlist.py --file data/vocabulary/your-list.csv \\\n" +
              "  --source \"where it came from\""}
          </pre>
          <p className="muted">
            The importer reads any CSV or TSV with a <code>word</code> and <code>level</code>
            {" "}column. The app ships no word list of its own.
          </p>
        </section>
      )}

      {loading && <Loading label="Picking words…" />}

      {!loading && finished && (
        <section className="panel">
          <EmptyState title={cards.length ? "Session complete" : "Nothing due right now"} />
          <p className="muted">
            {cards.length
              ? "Reviewed words will come back when their interval elapses."
              : "No words are due at these levels. Add a level or import more words."}
          </p>
          <button
            type="button"
            className="button"
            onClick={() => setSessionKey((value) => value + 1)}
          >
            Check again
          </button>
        </section>
      )}

      {!loading && !finished && current && (
        <section className="panel vocab-card">
          <div className="progress-bar" aria-hidden="true">
            <span style={{ width: `${Math.max(2, progress)}%` }} />
          </div>
          <div className="vocab-card__meta">
            <Badge tone={STATUS_TONE[current.status]}>{STATUS_LABEL[current.status]}</Badge>
            <Badge tone="info">{current.level}</Badge>
            {current.part_of_speech && <span className="muted">{current.part_of_speech}</span>}
            {current.topic && <span className="muted">{current.topic}</span>}
            <span className="muted">
              {index + 1} / {cards.length}
            </span>
          </div>

          {revealed ? (
            <>
              <h2 className="vocab-card__word">{current.word}</h2>
              {current.definition ? (
                <>
                  <p>{current.definition}</p>
                  {current.definition_source?.startsWith("ai:") && (
                    <p className="muted">
                      Written by {current.definition_source.slice(3)}.
                    </p>
                  )}
                </>
              ) : (
                <p className="muted" aria-live="polite">
                  {pending.includes(current.id)
                    ? "Writing the meaning…"
                    : "The meaning could not be written. Use your own knowledge for this one."}
                </p>
              )}              {current.example && (
                <blockquote className="vocab-card__example">{current.example}</blockquote>
              )}
              <div className="vocab-card__actions">
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => void grade("forgot")}
                  disabled={busy}
                >
                  Forgot
                </button>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => void grade("unsure")}
                  disabled={busy}
                >
                  Not sure
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={() => void grade("known")}
                  disabled={busy}
                >
                  Knew it
                </button>
              </div>
              <p className="muted">
                &quot;Forgot&quot; resets the interval and counts a lapse. &quot;Not sure&quot;
                brings the word back tomorrow without penalising you.
              </p>
            </>
          ) : (
            <>
              <p className="muted">Do you know what this means?</p>
              <h2 className="vocab-card__word">{current.word}</h2>
              <div className="vocab-card__actions">
                <button
                  type="button"
                  className="button button--verdict-no"
                  onClick={() => void reveal()}
                >
                  I don&apos;t know it
                </button>
                <button
                  type="button"
                  className="button button--verdict-yes"
                  onClick={() => void dismiss()}
                  disabled={busy}
                >
                  I already know it
                </button>
              </div>
              <p className="muted">
                Saying you don&apos;t know it shows the meaning and saves it for next time.
              </p>
            </>
          )}
        </section>
      )}
    </div>
  );
}
