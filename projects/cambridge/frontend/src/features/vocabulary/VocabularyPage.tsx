import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api, ApiError } from "../../services/api";
import { playSound } from "../../services/sound";
import {
  isVocabAutoAdvanceEnabled,
  isVocabHardModeEnabled,
  setVocabAutoAdvanceEnabled,
  setVocabHardModeEnabled,
  vocabAutoAdvanceDelayMs,
} from "../../services/vocabularySettings";
import { renderFilled, renderGap } from "../../utils/cloze";
import { posLabel } from "../../utils/format";
import type {
  VocabularyCloze,
  VocabularyClozeDifficulty,
  VocabularyStats,
  VocabularyWord,
} from "../../types";

const STATUS_TONE: Record<VocabularyWord["status"], "neutral" | "info" | "success"> = {
  new: "neutral",
  learning: "info",
  known: "success",
};

const STATUS_LABEL: Record<VocabularyWord["status"], string> = {
  new: "Nueva",
  learning: "Aprendiendo",
  known: "Sabida",
};

/** In CEFR order, so a selection reads as a range however it was clicked. */
const ALL_LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"] as const;
const LEVELS_KEY = "cambridge:vocab-levels";
const MODE_KEY = "cambridge:vocab-mode";
/**
 * How many upcoming cards to have written in the background.
 *
 * The learner chose Fill the gap, so every card in this session needs a sentence;
 * asking for most of the session is not a guess. Three was too few: answering
 * quickly outran the queue and the next card waited anyway. Sentences are cached
 * for good, so work done for a session that is abandoned is reused later.
 */
const PREFETCH_AHEAD = 8;

/**
 * Two ways to review the same word list.
 *
 * `know` asks whether the learner knows the word and is answered from memory.
 * `cloze` puts the word in a gap with three wrong options, which cannot be
 * answered by feel: one option is a near-miss and the other two are clearly
 * wrong, so the card tests whether the word is really there.
 */
type ReviewMode = "know" | "cloze";

function storedMode(): ReviewMode {
  try {
    return window.localStorage.getItem(MODE_KEY) === "cloze" ? "cloze" : "know";
  } catch {
    return "know";
  }
}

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
  const [mode, setMode] = useState<ReviewMode>(() => storedMode());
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

  // --- Gap exercise state -------------------------------------------------
  const [cloze, setCloze] = useState<VocabularyCloze | null>(null);
  const [clozeGraded, setClozeGraded] = useState<VocabularyCloze | null>(null);
  const [clozeLoading, setClozeLoading] = useState(false);
  const [clozeError, setClozeError] = useState<string | null>(null);
  // The meaning is written by the model on demand, so the graded card needs a
  // short "writing…" state instead of claiming none exists.
  const [clozeDefining, setClozeDefining] = useState(false);
  // Which card the in-flight definition request belongs to, so a late answer
  // cannot clear the state of the card that replaced it.
  const definingFor = useRef<number | null>(null);
  // Device preference: after a correct gap answer, move on by itself. Read once
  // on mount so the pace cannot change halfway through a card, and the delay is
  // the value configured in Settings (0,5 s by default).
  const [autoAdvance, setAutoAdvance] = useState(() => isVocabAutoAdvanceEnabled());
  const [autoAdvanceDelayMs] = useState(() => vocabAutoAdvanceDelayMs());
  // Hard mode swaps the wrong options for plausible ones. It is a device
  // preference like the pace, and it selects a *different* stored exercise, so
  // toggling it reloads the card instead of reusing the sentence on screen.
  const [hardMode, setHardMode] = useState(() => isVocabHardModeEnabled());
  const difficulty: VocabularyClozeDifficulty = hardMode ? "hard" : "standard";
  // Pending auto-advance, so a manual "Siguiente palabra", a mode change or a
  // new session can cancel it. Without this, a fire after the learner advanced
  // by hand would skip a word.
  const autoAdvanceTimer = useRef<number | null>(null);
  // Sentences already asked for in this session, so a rerender cannot bill the
  // same word twice.
  const clozeRequested = useRef<Set<number>>(new Set());
  // Cards whose sentence has already been asked for in the background, so a
  // rerender does not queue the same prefetch twice.
  const prefetched = useRef<Set<number>>(new Set());
  // The word currently on screen. A sentence requested for the previous card can
  // arrive after the learner has moved on (or after a session reload), and
  // showing it next to a different word is worse than showing nothing.
  const onScreen = useRef<number | null>(null);

  // Read inside callbacks that must not reload the session when the mode changes.
  const modeRef = useRef(mode);
  useEffect(() => {
    modeRef.current = mode;
  }, [mode]);

  // Same reason: the prefetch and the retry callbacks outlive a render and must
  // use the difficulty of the moment, not the one captured when they were made.
  const difficultyRef = useRef<VocabularyClozeDifficulty>("standard");
  useEffect(() => {
    difficultyRef.current = hardMode ? "hard" : "standard";
  }, [hardMode]);

  /** Drop a pending automatic move, if there is one. */
  const cancelAutoAdvance = useCallback(() => {
    if (autoAdvanceTimer.current !== null) {
      window.clearTimeout(autoAdvanceTimer.current);
      autoAdvanceTimer.current = null;
    }
  }, []);

  // Leaving the page must not keep a timer alive that advances a card the
  // learner can no longer see.
  useEffect(() => cancelAutoAdvance, [cancelAutoAdvance]);

  /**
   * Ask the backend to write sentences for the given cards, once each.
   *
   * Fire and forget: a failed prefetch only means the next card waits the usual
   * few seconds, which is exactly what happened before, so it must never surface
   * as an error on a card the learner is reading.
   */
  const queuePrefetch = useCallback((ids: number[]) => {
    const pending = ids
      .filter((id) => !prefetched.current.has(id))
      .slice(0, PREFETCH_AHEAD);
    if (pending.length === 0) return;

    pending.forEach((id) => prefetched.current.add(id));
    api.prefetchVocabularyClozes(pending, difficultyRef.current).catch(() => {
      // Let a later card retry rather than leaving them marked as done.
      pending.forEach((id) => prefetched.current.delete(id));
    });
  }, []);

  const load = useCallback(async () => {
    cancelAutoAdvance();
    setLoading(true);
    setError(null);
    setFinished(false);
    setIndex(0);
    setRevealed(false);
    requested.current.clear();
    clozeRequested.current.clear();
    prefetched.current.clear();
    setCloze(null);
    setClozeGraded(null);
    setClozeDefining(false);
    try {
      const session = await api.vocabularySession(selectedLevels);
      setCards(session.cards);
      if (session.cards.length === 0) setFinished(true);
      // Start writing from the second card while the first one loads, instead of
      // waiting for its sentence to come back before queueing anything.
      if (modeRef.current === "cloze" && session.cards.length > 1) {
        queuePrefetch(session.cards.slice(1).map((card) => card.id));
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudieron cargar las palabras");
    } finally {
      setLoading(false);
    }
  }, [selectedLevels, queuePrefetch, cancelAutoAdvance]);

  useEffect(() => {
    void load();
  }, [load, sessionKey]);

  const current = cards[index] ?? null;

  /**
   * Prepare the cards that follow the one on screen.
   *
   * The window keeps sliding as the learner advances, so a session that started
   * with the first eight cards queued keeps the next eight covered.
   */
  const prefetchNext = useCallback(() => {
    if (mode !== "cloze" || cards.length === 0) return;
    queuePrefetch(cards.slice(index + 1, index + 1 + PREFETCH_AHEAD).map((card) => card.id));
  }, [cards, index, mode, queuePrefetch]);

  // The loading effect runs on card changes, so it must call the newest version
  // of the prefetcher without having it in its dependency list.
  const prefetchRef = useRef(prefetchNext);
  useEffect(() => {
    prefetchRef.current = prefetchNext;
  }, [prefetchNext]);

  /**
   * Ask for the gap sentence of the card on screen.
   *
   * Only in gap mode, and only once per word: the sentence is written by the
   * model the first time and stored, so coming back to the word later is free.
   */
  useEffect(() => {
    if (mode !== "cloze" || !current || clozeGraded) return;
    onScreen.current = current.id;
    // Same word but the other difficulty is a different exercise, so the
    // sentence on screen cannot be reused.
    if (cloze?.entry_id === current.id && cloze.difficulty === difficulty) return;
    if (clozeRequested.current.has(current.id)) return;

    const requestedFor = current.id;
    clozeRequested.current.add(requestedFor);
    setClozeLoading(true);
    setClozeError(null);
    setCloze(null);

    /**
     * Fetch the sentence, retrying once if the prefetch still holds it.
     *
     * A 409 means the sentence is being written right now, not that anything is
     * broken: the prefetch simply had not finished when the learner arrived. The
     * backend already waited; one more attempt turns that race into a short pause
     * instead of an error panel.
     */
    const load = async (attempt = 0): Promise<void> => {
      try {
        const body = await api.vocabularyCloze(requestedFor, difficulty);
        // Discard an answer for a word that is no longer on screen.
        if (onScreen.current === requestedFor) setCloze(body);
        prefetchRef.current();
      } catch (caught) {
        const stillWriting =
          caught instanceof ApiError && (caught.status === 409 || caught.status === 425);
        if (stillWriting && attempt < 1) {
          await load(attempt + 1);
          return;
        }
        // Let a later visit retry instead of remembering a failure as done.
        clozeRequested.current.delete(requestedFor);
        if (onScreen.current !== requestedFor) return;
        setClozeError(
          caught instanceof Error ? caught.message : "No se pudo crear este ejercicio",
        );
      } finally {
        if (attempt === 0 && onScreen.current === requestedFor) {
          setClozeLoading(false);
        }
      }
    };

    void load();
  }, [mode, current, cloze, clozeGraded, difficulty]);

  async function answerCloze(choice: string) {
    if (!current || busy || clozeGraded) return;
    setBusy(true);
    setClozeError(null);
    try {
      const graded = await api.answerVocabularyCloze(current.id, choice, difficulty);
      setClozeGraded(graded);
      playSound(graded.correct ? "correct" : "incorrect");
      // A correct answer is the only one that moves on by itself: a wrong one
      // shows the meaning and waits, because that is the part worth reading.
      const willAdvance = graded.correct && autoAdvance;
      if (willAdvance) {
        cancelAutoAdvance();
        autoAdvanceTimer.current = window.setTimeout(() => {
          autoAdvanceTimer.current = null;
          advance();
        }, autoAdvanceDelayMs);
      }
      // Grading moves the schedule, so the counters must not lag behind it.
      statsState.reload();

      // The card stays on screen (a wrong answer, or auto-advance off), so the
      // meaning is worth its model call: there is nothing else to read while it
      // is missing, and it is stored for good afterwards. When the card is about
      // to disappear on its own the meaning would never be seen, so it is not
      // paid for.
      if (!willAdvance && !graded.definition) {
        const card = current.id;
        definingFor.current = card;
        setClozeDefining(true);
        api
          .defineWord(card)
          .then((described) =>
            setClozeGraded((previous) =>
              previous && previous.entry_id === described.id
                ? { ...previous, definition: described.definition }
                : previous,
            ),
          )
          // A missing explanation must not become an error on a graded card.
          .catch(() => undefined)
          .finally(() => {
            // Only clear the state of the card that asked for it.
            if (definingFor.current === card) {
              definingFor.current = null;
              setClozeDefining(false);
            }
          });
      }
    } catch (caught) {
      setClozeError(
        caught instanceof Error ? caught.message : "No se pudo guardar la respuesta",
      );
    } finally {
      setBusy(false);
    }
  }

  async function retryCloze() {
    if (!current) return;
    setClozeError(null);
    clozeRequested.current.delete(current.id);
    try {
      await api.resetVocabularyCloze(current.id, difficultyRef.current);
    } catch {
      // The reset is best effort: fetching again still tries to build one.
    }
    setCloze(null);
  }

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
      setError(caught instanceof Error ? caught.message : "No se pudo guardar el repaso");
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
      setError(caught instanceof Error ? caught.message : "No se pudo saltar la palabra");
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
        caught instanceof Error ? caught.message : "No se pudo obtener el significado",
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

  useEffect(() => {
    try {
      window.localStorage.setItem(MODE_KEY, mode);
    } catch {
      // Storage can be unavailable; the mode then lasts for this page view.
    }
  }, [mode]);

  function advance() {
    // Cleared first: a manual advance must not let a pending timer fire on the
    // card that just appeared.
    cancelAutoAdvance();
    setRevealed(false);
    setError(null);
    // Each word gets its own sentence, so nothing about the gap exercise may
    // survive into the next card.
    setCloze(null);
    setClozeGraded(null);
    setClozeError(null);
    setClozeDefining(false);
    definingFor.current = null;
    if (index + 1 >= cards.length) {
      setFinished(true);
      statsState.reload();
    } else {
      setIndex(index + 1);
    }
  }

  function toggleAutoAdvance() {
    const next = !autoAdvance;
    setAutoAdvance(next);
    setVocabAutoAdvanceEnabled(next);
    // Turning it off while the current card is waiting must stop the move.
    if (!next) cancelAutoAdvance();
  }

  function toggleHardMode() {
    const next = !hardMode;
    setHardMode(next);
    setVocabHardModeEnabled(next);
    // The two difficulties are different sentences. Drop the card on screen and
    // forget what was requested, so the effect fetches the other exercise
    // instead of showing a sentence for the mode the learner just left.
    setCloze(null);
    setClozeGraded(null);
    setClozeError(null);
    setClozeDefining(false);
    definingFor.current = null;
    if (current) clozeRequested.current.delete(current.id);
    prefetched.current.clear();
  }

  const progress = useMemo(
    () => (cards.length ? Math.round(((index + (finished ? 1 : 0)) / cards.length) * 100) : 0),
    [cards.length, index, finished],
  );

  if (statsState.loading && !statsState.data) return <Loading label="Cargando vocabulario…" />;

  const stats: VocabularyStats | null | undefined = statsState.data;

  return (
    <div className="stack">
      <PageHeader
        title="Vocabulario"
        subtitle="Palabras de la lista importada, repasadas con el mismo calendario de repetición espaciada que los temas."
        actions={
          <button
            type="button"
            className="button button--secondary"
            onClick={() => setSessionKey((value) => value + 1)}
          >
            Nueva sesión
          </button>
        }
      />

      {error && <ErrorPanel message={error} />}

      <section className="panel vocab-levels" aria-label="Niveles para repasar">
        <div className="vocab-levels__head">
          <div>
            <span className="vocab-stats__label">Niveles para repasar</span>
            <p className="muted vocab-levels__hint">
              {levels.length === 1
                ? `Solo ${levels[0]}. Añade otro nivel para mezclarlos en la misma sesión.`
                : `${levels.length} niveles mezclados en esta sesión.`}
            </p>
          </div>
          <div className="vocab-levels__total">
            <span className="vocab-levels__total-value">
              {countsState.loading && !countsState.data
                ? "…"
                : selectedTotal.toLocaleString("es-ES")}
            </span>
            <span className="vocab-levels__total-label">
              {selectedTotal === 1 ? "palabra en total" : "palabras en total"}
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
                    : `${count.toLocaleString("es-ES")} palabras en ${option}`
                }
              >
                {option}
                {count !== undefined && (
                  <span className="chip__count">{count.toLocaleString("es-ES")}</span>
                )}
              </button>
            );
          })}
        </div>
      </section>

      {stats && (
        <section className="vocab-stats">
          <div>
            <span className="vocab-stats__label">Para hoy</span>
            <strong>{stats.due_now}</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Aprendiendo</span>
            <strong>{stats.learning}</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Sabidas</span>
            <strong>{stats.known}</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Cobertura</span>
            <strong>{stats.coverage}%</strong>
          </div>
          <div>
            <span className="vocab-stats__label">Acierto</span>
            <strong>{stats.accuracy === null ? "—" : `${stats.accuracy}%`}</strong>
          </div>
        </section>
      )}

      <div className="vocab-modes" role="group" aria-label="Modo de repaso">
        <button
          type="button"
          className={mode === "know" ? "vocab-mode vocab-mode--on" : "vocab-mode"}
          aria-pressed={mode === "know"}
          onClick={() => setMode("know")}
        >
          <strong>¿La sabes?</strong>
          <span>¿Sabes qué significa la palabra?</span>
        </button>
        <button
          type="button"
          className={mode === "cloze" ? "vocab-mode vocab-mode--on" : "vocab-mode"}
          aria-pressed={mode === "cloze"}
          onClick={() => setMode("cloze")}
        >
          <strong>Completar el hueco</strong>
          <span>Elige la palabra que encaja en la frase.</span>
        </button>
      </div>

      <section className="panel vocab-options" aria-label="Opciones de completar el hueco">
        <label className="checkbox">
          <input
            type="checkbox"
            checked={hardMode}
            onChange={toggleHardMode}
            disabled={mode !== "cloze"}
          />
          <span>
            <strong>Muy difícil</strong> — las tres opciones encajan gramaticalmente; solo se
            resuelve con la colocación, la preposición o el matiz de significado.
          </span>
        </label>
        <p className="muted">
          {mode === "cloze"
            ? hardMode
              ? "Cada palabra usa una frase distinta de la del modo normal, guardada aparte: puedes volver atrás sin perderla."
              : "Sin esta opción, dos de las tres respuestas se descartan de un vistazo. Actívala para obligarte a leer el matiz."
            : "Se aplica al modo «Completar el hueco»; cámbialo arriba para usarlo."}
        </p>
      </section>

      {stats && (
        <p className="muted">
          El acierto cuenta las palabras que has juzgado: «ya la sabía» y «la sabía» cuentan como
          acertadas, «la he olvidado» cuenta como fallada, y «no estoy seguro» queda fuera porque no
          es un veredicto.
          {stats.accuracy === null && " Se queda vacío hasta que juzgues alguna."}
        </p>
      )}

      {stats && stats.total_words === 0 && (
        <section className="panel">
          <EmptyState title="Todavía no hay palabras importadas" />
          <p className="muted">Importa una lista de palabras que tengas derecho a usar:</p>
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

      {loading && <Loading label="Eligiendo palabras…" />}

      {!loading && finished && (
        <section className="panel">
          <EmptyState
            title={cards.length ? "Sesión completada" : "Ahora mismo no toca nada"}
          />
          <p className="muted">
            {cards.length
              ? "Las palabras repasadas volverán cuando venza su intervalo."
              : "No hay palabras pendientes en estos niveles. Añade un nivel o importa más palabras."}
          </p>
          <button
            type="button"
            className="button"
            onClick={() => setSessionKey((value) => value + 1)}
          >
            Comprobar otra vez
          </button>
        </section>
      )}

      {!loading && !finished && current && mode === "cloze" && (
        <section className="panel vocab-card vocab-cloze">
          <div className="progress-bar" aria-hidden="true">
            <span style={{ width: `${Math.max(2, progress)}%` }} />
          </div>
          <div className="vocab-card__meta">
            <Badge tone="info">{current.level}</Badge>
            {cloze?.difficulty === "hard" && <Badge tone="warning">Muy difícil</Badge>}
            {current.part_of_speech && <span className="muted">{posLabel(current.part_of_speech)}</span>}
            {current.topic && <span className="muted">{current.topic}</span>}
            <span className="muted">
              {index + 1} / {cards.length}
            </span>
            {/* The pace switch lives next to the card it changes, not only in
                Settings: this is where the learner notices it is too fast. */}
            <button
              type="button"
              className={autoAdvance ? "chip chip--on" : "chip"}
              aria-pressed={autoAdvance}
              onClick={toggleAutoAdvance}
              title={
                autoAdvance
                  ? `Las respuestas correctas pasan solas en ${(autoAdvanceDelayMs / 1000).toLocaleString("es-ES")} s`
                  : "Las respuestas correctas esperan a que pulses Siguiente palabra"
              }
            >
              {autoAdvance ? "Avance automático: sí" : "Avance automático: no"}
            </button>
          </div>

          {clozeError && <ErrorPanel message={clozeError} />}

          {clozeLoading && <Loading label="Escribiendo una frase para esta palabra…" />}

          {clozeError && !clozeLoading && (
            <div className="vocab-card__actions">
              <button type="button" className="button" onClick={() => void retryCloze()}>
                Reintentar
              </button>
              <button
                type="button"
                className="button button--secondary"
                onClick={() => setMode("know")}
              >
                Usar «¿La sabes?» en esta sesión
              </button>
            </div>
          )}

          {cloze && cloze.entry_id === current.id && !clozeLoading && (
            <>
              <p className="muted">¿Qué palabra encaja en el hueco?</p>
              <p className="vocab-cloze__sentence">
                {clozeGraded
                  ? renderFilled(clozeGraded.sentence, clozeGraded.answer)
                  : renderGap(cloze.sentence, cloze.gap)}
              </p>

              <div className="vocab-cloze__options">
                {cloze.options.map((option) => {
                  const graded = clozeGraded;
                  const chosen = graded?.choice === option;
                  const isAnswer = graded?.answer === option;
                  let className = "vocab-cloze__option";
                  if (graded) {
                    if (isAnswer) className += " vocab-cloze__option--correct";
                    else if (chosen) className += " vocab-cloze__option--wrong";
                    else className += " vocab-cloze__option--muted";
                  }
                  return (
                    <button
                      key={option}
                      type="button"
                      className={className}
                      onClick={() => void answerCloze(option)}
                      disabled={busy || Boolean(graded)}
                      aria-pressed={chosen ?? false}
                    >
                      {option}
                      {graded && isAnswer && <span className="vocab-cloze__tick">✓</span>}
                      {graded && chosen && !isAnswer && (
                        <span className="vocab-cloze__tick">✗</span>
                      )}
                    </button>
                  );
                })}
              </div>

              {clozeGraded && (
                <div className="vocab-cloze__result" aria-live="polite">
                  <p
                    className={
                      clozeGraded.correct
                        ? "vocab-cloze__verdict vocab-cloze__verdict--correct"
                        : "vocab-cloze__verdict vocab-cloze__verdict--wrong"
                    }
                  >
                    {clozeGraded.correct ? "Correcto" : "Casi"}
                  </p>
                  <h2 className="vocab-card__word">{clozeGraded.word}</h2>
                  {clozeGraded.definition ? (
                    <p>{clozeGraded.definition}</p>
                  ) : clozeDefining ? (
                    <p className="muted">Escribiendo el significado…</p>
                  ) : (
                    <p className="muted">
                      Todavía no hay significado guardado para esta palabra. Usa «¿La sabes?» si
                      quieres que se escriba uno.
                    </p>
                  )}
                  {clozeGraded.example && (
                    <blockquote className="vocab-card__example">
                      {clozeGraded.example}
                    </blockquote>
                  )}
                  <button type="button" className="button" onClick={advance}>
                    Siguiente palabra
                  </button>
                  {clozeGraded.correct && autoAdvance && (
                    <p className="muted">
                      Pasando a la siguiente palabra en {(autoAdvanceDelayMs / 1000).toLocaleString("es-ES")} s…
                    </p>
                  )}
                </div>
              )}

              {cloze.source.startsWith("ai:") && !clozeGraded && (
                <p className="muted">
                  Frase escrita por {cloze.source.slice(3)}.{" "}
                  <button type="button" className="link-button" onClick={() => void retryCloze()}>
                    ¿Incorrecta o ambigua? Escribe otra
                  </button>
                </p>
              )}
            </>
          )}
        </section>
      )}

      {!loading && !finished && current && mode === "know" && (
        <section className="panel vocab-card">
          <div className="progress-bar" aria-hidden="true">
            <span style={{ width: `${Math.max(2, progress)}%` }} />
          </div>
          <div className="vocab-card__meta">
            <Badge tone={STATUS_TONE[current.status]}>{STATUS_LABEL[current.status]}</Badge>
            <Badge tone="info">{current.level}</Badge>
            {current.part_of_speech && <span className="muted">{posLabel(current.part_of_speech)}</span>}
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
                    <p className="muted">Escrito por {current.definition_source.slice(3)}.</p>
                  )}
                </>
              ) : (
                <p className="muted" aria-live="polite">
                  {pending.includes(current.id)
                    ? "Escribiendo el significado…"
                    : "No se pudo escribir el significado. Juzga con tu propio conocimiento en esta."}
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
                  La he olvidado
                </button>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => void grade("unsure")}
                  disabled={busy}
                >
                  No estoy seguro
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={() => void grade("known")}
                  disabled={busy}
                >
                  La sabía
                </button>
              </div>
              <p className="muted">
                «La he olvidado» reinicia el intervalo y cuenta un fallo. «No estoy seguro» devuelve
                la palabra mañana sin penalizarte.
              </p>
            </>
          ) : (
            <>
              <p className="muted">¿Sabes qué significa?</p>
              <h2 className="vocab-card__word">{current.word}</h2>
              <div className="vocab-card__actions">
                <button
                  type="button"
                  className="button button--verdict-no"
                  onClick={() => void reveal()}
                >
                  No la sé
                </button>
                <button
                  type="button"
                  className="button button--verdict-yes"
                  onClick={() => void dismiss()}
                  disabled={busy}
                >
                  Ya la sabía
                </button>
              </div>
              <p className="muted">
                Decir que no la sabes muestra el significado y lo guarda para la próxima vez.
              </p>
            </>
          )}
        </section>
      )}
    </div>
  );
}
