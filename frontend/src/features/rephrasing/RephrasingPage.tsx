import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import { relativeTime } from "../../utils/format";
import type {
  Exercise,
  ExerciseItem,
  RephrasingStructure,
  SubmissionResult,
} from "../../types";

const LEVELS = ["B1", "B2", "C1", "C2"] as const;

/**
 * Rephrasing practice.
 *
 * Cambridge asks for the same sentence said another way, and the exam expects a
 * fixed list of transformations: inversion, cleft sentences, passive with
 * reporting verbs, conditionals. This screen lists those transformations per
 * level and category, and practising one writes an exercise in the Part 4
 * format — first sentence, a second sentence with a gap, and the word that must
 * appear in the answer.
 *
 * The list is content an operator imports, so it is never hardcoded here.
 */
export function RephrasingPage() {
  const { level } = useLevel();
  const [selectedLevel, setSelectedLevel] = useState<string>(
    LEVELS.includes(level as (typeof LEVELS)[number]) ? level : "B1",
  );
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [practising, setPractising] = useState<RephrasingStructure | null>(null);
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);

  const catalogueState = useAsync(() => api.rephrasingCatalogue(), []);
  const structuresState = useAsync(
    () =>
      api.rephrasingStructures({
        level: selectedLevel,
        category: category || undefined,
        q: search || undefined,
      }),
    [selectedLevel, category, search],
  );

  const levelInfo = useMemo(
    () => catalogueState.data?.find((entry) => entry.level === selectedLevel) ?? null,
    [catalogueState.data, selectedLevel],
  );

  // Categories belong to one level: C1 has "Inversion" and B1 does not, so
  // keeping the choice across a level change would filter to nothing.
  useEffect(() => {
    setCategory("");
  }, [selectedLevel]);

  const structures = structuresState.data ?? [];

  /** Let the server choose, so the priority rule lives in one place. */
  async function practiseNow() {
    setPicking(true);
    setPickError(null);
    try {
      setPractising(
        await api.rephrasingNext({
          level: selectedLevel,
          category: category || undefined,
          q: search || undefined,
        }),
      );
    } catch (caught) {
      setPickError(
        caught instanceof Error ? caught.message : "No se pudo elegir una estructura",
      );
    } finally {
      setPicking(false);
    }
  }

  return (
    <div className="stack">
      <PageHeader
        title="Rephrasing"
        subtitle="Las transformaciones que pide Cambridge: di lo mismo de otra manera. Elige una estructura y practícala."
        actions={
          <button
            type="button"
            className="button"
            onClick={() => void practiseNow()}
            disabled={picking}
            title="Elige una estructura sin practicar o la que lleve más tiempo sin tocarse"
          >
            {picking ? "Eligiendo…" : "Practicar ahora"}
          </button>
        }
      />

      <section className="panel">
        <div className="chip-row" role="group" aria-label="Nivel">
          {LEVELS.map((option) => {
            const info = catalogueState.data?.find((entry) => entry.level === option);
            const active = option === selectedLevel;
            return (
              <button
                key={option}
                type="button"
                className={active ? "chip chip--on" : "chip"}
                aria-pressed={active}
                onClick={() => setSelectedLevel(option)}
              >
                {option}
                {info && <span className="chip__count">{info.total}</span>}
              </button>
            );
          })}
        </div>

        {levelInfo && (
          <div className="filters filters--compact" style={{ marginTop: 14 }}>
            <label className="field field--grow">
              <span>Buscar estructura</span>
              <input
                type="search"
                value={search}
                placeholder="p. ej. inversion, hardly, wish"
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Categoría</span>
              <select value={category} onChange={(event) => setCategory(event.target.value)}>
                <option value="">Todas las categorías</option>
                {levelInfo.categories.map((entry) => (
                  <option key={entry.category} value={entry.category}>
                    {entry.category} ({entry.count})
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
      </section>

      {pickError && <ErrorPanel message={pickError} />}

      {practising ? (
        <RephrasingExercise
          structure={practising}
          onClose={() => setPractising(null)}
          onAnother={() => setPractising(null)}
        />
      ) : structuresState.loading && !structuresState.data ? (
        <Loading label="Cargando estructuras…" />
      ) : structuresState.error ? (
        <ErrorPanel message={structuresState.error} onRetry={structuresState.reload} />
      ) : structures.length === 0 ? (
        <EmptyState title="No hay estructuras para estos filtros">
          {catalogueState.data?.length
            ? "Prueba con otra búsqueda u otra categoría."
            : "Importa una lista de estructuras para empezar a practicar."}
        </EmptyState>
      ) : (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Estructuras de {selectedLevel}</h2>
              <p>
                {structures.length} {structures.length === 1 ? "estructura" : "estructuras"}. Cada
                una genera un ejercicio de transformación con la palabra dada.
              </p>
            </div>
          </div>
          <ul className="structure-list">
            {structures.map((structure) => (
              <li key={structure.id} className="structure">
                <div>
                  <strong>{structure.text}</strong>
                  <span className="muted">{structure.category}</span>
                </div>
                <button
                  type="button"
                  className="button button--small"
                  onClick={() => setPractising(structure)}
                >
                  Practicar
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** Split a Part 4 prompt into its two sentences and the key word. */
function splitPrompt(item: ExerciseItem): {
  first: string;
  second: string;
  keyWord: string;
} {
  const keyWord = String(item.metadata?.key_word ?? "").trim();
  const lines = item.prompt
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  // Some items arrive as one paragraph: fall back to splitting on the gap word
  // rather than showing a single unreadable blob.
  if (lines.length < 2) {
    return { first: item.prompt, second: "", keyWord };
  }
  const [first, second] = lines;
  return { first, second, keyWord };
}

function RephrasingExercise({
  structure,
  onClose,
  onAnother,
}: {
  structure: RephrasingStructure;
  onClose: () => void;
  onAnother: () => void;
}) {
  const [exercise, setExercise] = useState<Exercise | null>(null);
  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const generate = useCallback(async () => {
    setBusy(true);
    setError(null);
    setResult(null);
    setAnswers({});
    try {
      setExercise(await api.generateRephrasing(structure.id));
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "No se pudo generar el ejercicio",
      );
    } finally {
      setBusy(false);
    }
  }, [structure.id]);

  useEffect(() => {
    void generate();
  }, [generate]);

  const outcomes = useMemo(() => {
    const map = new Map<string, SubmissionResult["results"][number]>();
    for (const row of result?.results ?? []) map.set(row.item_id, row);
    return map;
  }, [result]);

  const allAnswered = Boolean(
    exercise && exercise.items.every((item) => (answers[item.id] ?? "").trim().length > 0),
  );

  async function submit() {
    if (!exercise) return;
    setBusy(true);
    setError(null);
    try {
      const submission = await api.submitAttempts(
        exercise.id,
        exercise.items.map((item) => ({ item_id: item.id, answer: answers[item.id] ?? "" })),
      );
      setResult(submission);
      playOutcome(submission.results);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudieron enviar las respuestas");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <div className="panel__header">
        <div>
          <h2>{structure.text}</h2>
          <p>
            {structure.category}
            {structure.last_practised_at !== undefined && (
              <span className="muted">
                {" · "}
                {structure.last_practised_at
                  ? relativeTime(structure.last_practised_at)
                  : "sin practicar todavía"}
              </span>
            )}
          </p>
        </div>
        <button type="button" className="button button--secondary button--small" onClick={onClose}>
          Volver a la lista
        </button>
      </div>

      {error && (
        <ErrorPanel
          message={error}
          onRetry={exercise ? undefined : () => void generate()}
        />
      )}

      {busy && !exercise && <Loading label="Escribiendo el ejercicio…" />}

      {exercise && (
        <>
          <p className="instructions">{exercise.instructions}</p>
          {result && (
            <section className="score-banner">
              <div>
                <span className="score-banner__label">Tu puntuación</span>
                <strong>
                  {result.score} / {result.max_score} · {result.percentage}%
                </strong>
              </div>
              <span>
                {result.correct_count} de {result.item_count} correctas
              </span>
            </section>
          )}

          <form
            className="exercise-form"
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            {exercise.items.map((item) => {
              const parts = splitPrompt(item);
              const outcome = outcomes.get(item.id);
              const itemClass = outcome
                ? outcome.is_correct
                  ? "item-card item-card--correct"
                  : "item-card item-card--incorrect"
                : "item-card";
              return (
                <article key={item.id} className={itemClass}>
                  <div className="item-card__head">
                    <span className="item-number">{item.position}</span>
                    <p className="item-prompt">{parts.first}</p>
                    {parts.keyWord && <Badge tone="warning">Palabra: {parts.keyWord}</Badge>}
                  </div>

                  {parts.second && (
                    <p className="item-prompt rephrasing-target">{parts.second}</p>
                  )}

                  <label className="field">
                    <span>Tu transformación</span>
                    <input
                      type="text"
                      value={answers[item.id] ?? ""}
                      disabled={Boolean(result)}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder="Escribe solo lo que falta, sin la palabra dada"
                      onChange={(event) =>
                        setAnswers((previous) => ({ ...previous, [item.id]: event.target.value }))
                      }
                    />
                  </label>

                  {outcome && (
                    <div
                      className={`feedback feedback--${outcome.is_correct ? "correct" : "incorrect"}`}
                    >
                      <strong>{outcome.is_correct ? "Correcto" : "Incorrecto"}</strong>
                      {!outcome.is_correct && outcome.correct_answers.length > 0 && (
                        <p>
                          Respuesta correcta: <strong>{outcome.correct_answers[0]}</strong>
                          {outcome.correct_answers.length > 1 && (
                            <span className="muted">
                              {" "}
                              (también se acepta: {outcome.correct_answers.slice(1).join(", ")})
                            </span>
                          )}
                        </p>
                      )}
                      <p>{outcome.explanation || outcome.feedback}</p>
                    </div>
                  )}
                </article>
              );
            })}

            <div className="exercise-actions">
              <span className="muted">
                {Object.values(answers).filter((value) => value.trim()).length} de{" "}
                {exercise.items.length} respondidas
              </span>
              {result ? (
                <div className="button-row">
                  <button type="button" className="button" onClick={() => void generate()}>
                    Otra tanda
                  </button>
                  <button type="button" className="button button--secondary" onClick={onAnother}>
                    Otra estructura
                  </button>
                </div>
              ) : (
                <button
                  type="submit"
                  className="button"
                  disabled={!allAnswered || busy}
                  title={allAnswered ? undefined : "Responde todas las frases primero"}
                >
                  {busy ? "Corrigiendo…" : "Enviar respuestas"}
                </button>
              )}
            </div>
          </form>
        </>
      )}
    </section>
  );
}
