import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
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

/**
 * Vocabulary review.
 *
 * The card hides the meaning until the learner commits to an answer, because
 * seeing it first turns recall into recognition. Grading is three-way: "known"
 * and "forgot" drive the shared scheduler, while "unsure" schedules a short
 * interval without counting a lapse.
 *
 * Meanings are written by the configured model when the imported list has none.
 * The request starts as soon as the word appears, not when the learner reveals
 * it, so thinking time is spent writing instead of waiting; the backend also
 * prefetches the rest of the session once the cards are served.
 */
export function VocabularyPage() {
  const { level } = useLevel();
  const statsState = useAsync(() => api.vocabularyStats(level), [level]);
  const [cards, setCards] = useState<VocabularyWord[]>([]);
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);
  const [sessionKey, setSessionKey] = useState(0);
  // Requests already sent, so a re-render cannot ask twice for the same meaning.
  const requested = useRef<Set<number>>(new Set());

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setFinished(false);
    setIndex(0);
    setRevealed(false);
    requested.current.clear();
    try {
      const session = await api.vocabularySession(level);
      setCards(session.cards);
      if (session.cards.length === 0) setFinished(true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load words");
    } finally {
      setLoading(false);
    }
  }, [level]);

  useEffect(() => {
    void load();
  }, [load, sessionKey]);

  const current = cards[index] ?? null;

  async function grade(result: "known" | "forgot" | "unsure") {
    if (!current) return;
    setBusy(true);
    try {
      await api.reviewWord(current.id, result);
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
      statsState.reload();
      advance();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not skip the word");
    } finally {
      setBusy(false);
    }
  }

  /**
   * Make sure the current card has a meaning to show.
   *
   * Called as soon as the word appears. It is not awaited by anything: when the
   * answer arrives the card fills itself in, and if it never does the panel says
   * so instead of leaving an empty space.
   */
  const ensureDefinition = useCallback(async (card: VocabularyWord) => {
    if (card.definition || requested.current.has(card.id)) return;
    requested.current.add(card.id);
    setPending((ids) => (ids.includes(card.id) ? ids : [...ids, card.id]));
    try {
      const updated = await api.defineWord(card.id);
      setCards((rows) => rows.map((row) => (row.id === updated.id ? updated : row)));
    } catch (caught) {
      // Let a later visit retry rather than hiding the card behind a failed request.
      requested.current.delete(card.id);
      setError(
        caught instanceof Error ? caught.message : "Could not get the meaning of this word",
      );
    } finally {
      setPending((ids) => ids.filter((id) => id !== card.id));
    }
  }, []);

  useEffect(() => {
    if (current) void ensureDefinition(current);
  }, [current, ensureDefinition]);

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

      {stats && stats.total_words === 0 && (
        <section className="panel">
          <EmptyState title="No words imported yet" />
          <p className="muted">
            Build the starter list from this repository&apos;s catalogue, or import your own:
          </p>
          <pre className="code-block">
            {".venv/bin/python scripts/build_starter_vocabulary.py\n" +
              ".venv/bin/python scripts/import_wordlist.py --file data/vocabulary/starter.csv \\\n" +
              "  --source \"catalogue-derived\""}
          </pre>
          <p className="muted">
            The importer reads any CSV or TSV with a <code>word</code> and <code>level</code>
            {" "}column. The app ships no third-party word list.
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
              : "No words are due at this level. Try a higher level or import more words."}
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
              )}
              {current.example && (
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
                <button type="button" className="button" onClick={() => setRevealed(true)}>
                  Show meaning
                </button>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => void dismiss()}
                  disabled={busy}
                >
                  I already know it
                </button>
              </div>
              <p className="muted">
                Say the meaning to yourself before revealing it: that is what makes the review
                count.
              </p>
            </>
          )}
        </section>
      )}
    </div>
  );
}
