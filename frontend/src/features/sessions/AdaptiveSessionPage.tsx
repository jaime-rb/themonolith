import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useProfile } from "../../context/ProfileContext";
import { ApiError, api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import type { Exercise, PlanStep, StudySession, SubmissionResult } from "../../types";
import {
  examGoalLabel,
  exerciseLabel,
  percent,
  reasonLabel,
  reasonTone,
} from "../../utils/format";

const SIZES = [3, 5, 7];

interface StepOutcome {
  step: PlanStep;
  correct: number;
  total: number;
  skipped: boolean;
}

const LETTERS = "ABCDEFGH";

export function AdaptiveSessionPage() {
  const { level } = useLevel();
  const { profile } = useProfile();

  const [size, setSize] = useState(5);
  const [session, setSession] = useState<StudySession | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [exercise, setExercise] = useState<Exercise | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [outcomes, setOutcomes] = useState<StepOutcome[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);

  const plan = session?.plan ?? [];
  const step = plan[stepIndex] ?? null;

  const totals = useMemo(() => {
    const answered = outcomes.filter((entry) => !entry.skipped);
    return {
      correct: answered.reduce((sum, entry) => sum + entry.correct, 0),
      total: answered.reduce((sum, entry) => sum + entry.total, 0),
      skipped: outcomes.filter((entry) => entry.skipped).length,
      completed: answered.length,
    };
  }, [outcomes]);

  async function loadStep(nextSession: StudySession, index: number) {
    const target = nextSession.plan[index];
    setStepIndex(index);
    setExercise(null);
    setAnswers({});
    setResult(null);
    setError(null);
    if (!target) return;

    setBusy(true);
    try {
      // A rephrasing step is a key word transformation of one imported structure,
      // which is a different endpoint from a normal topic exercise.
      const generated =
        target.kind === "rephrasing" && target.structure_id !== null
          ? await api.generateRephrasing(target.structure_id)
          : await api.generateExercise({
              level: nextSession.level_code ?? level,
              topic_id: target.topic_id ?? undefined,
              exercise_type: target.exercise_type,
            });
      setExercise(generated);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "No se pudo generar este paso";
      setError(`${target.topic_name}: ${message}`);
    } finally {
      setBusy(false);
    }
  }

  async function start() {
    setBusy(true);
    setError(null);
    setOutcomes([]);
    setFinished(false);
    try {
      const created = await api.createAdaptiveSession({ level, size });
      setSession(created);
      await loadStep(created, 0);
    } catch (caught) {
      const detail =
        caught instanceof ApiError && typeof caught.detail === "string"
          ? caught.detail
          : caught instanceof Error
            ? caught.message
            : "No se pudo iniciar la sesión";
      setError(detail);
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!exercise || !step || !session) return;
    setBusy(true);
    setError(null);
    try {
      const submission = await api.submitAttempts(
        exercise.id,
        exercise.items.map((item) => ({ item_id: item.id, answer: answers[item.id] ?? "" })),
        session.id,
      );
      setResult(submission);
      playOutcome(submission.results);
      setOutcomes((previous) => [
        ...previous,
        {
          step,
          correct: submission.correct_count,
          total: submission.item_count,
          skipped: false,
        },
      ]);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudieron enviar tus respuestas");
    } finally {
      setBusy(false);
    }
  }

  async function next() {
    if (!session) return;
    const nextIndex = stepIndex + 1;
    if (nextIndex < plan.length) {
      await loadStep(session, nextIndex);
      return;
    }

    setBusy(true);
    try {
      await api.finishSession(session.id);
      setFinished(true);
      setExercise(null);
      setResult(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo cerrar la sesión");
    } finally {
      setBusy(false);
    }
  }

  function skipStep() {
    if (!step) return;
    setOutcomes((previous) => [...previous, { step, correct: 0, total: 0, skipped: true }]);
    void next();
  }

  function reset() {
    setSession(null);
    setStepIndex(0);
    setExercise(null);
    setResult(null);
    setOutcomes([]);
    setFinished(false);
    setError(null);
  }

  const allAnswered = Boolean(
    exercise && exercise.items.every((item) => (answers[item.id] ?? "").trim().length > 0),
  );

  return (
    <div className="stack">
      <PageHeader
        title="Sesión adaptativa"
        subtitle={`Una secuencia corta elegida con tu evidencia de ${level}: primero los repasos pendientes, luego los temas flojos y por último contenido nuevo.`}
        actions={
          <Link to="/practice" className="button button--secondary">
            Elegir un solo tema
          </Link>
        }
      />

      {!session && (
        <section className="panel panel--accent">
          <h2>Preparar una sesión</h2>
          <p>
            Los pasos se eligen a partir de tu dominio, tu calendario de repetición espaciada y
            tus errores recientes. Cada paso usa un formato que el proveedor actual sabe generar.
          </p>
          <div className="filters filters--compact">
            <label className="field">
              <span>Pasos</span>
              <select value={size} onChange={(event) => setSize(Number(event.target.value))}>
                {SIZES.map((value) => (
                  <option key={value} value={value}>
                    {value} pasos
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="button-row">
            <button type="button" className="button" onClick={() => void start()} disabled={busy}>
              {busy ? "Planificando…" : "Empezar sesión"}
            </button>
            <span className="muted">
              {profile?.target_exam
                ? `Preparando ${examGoalLabel(profile.target_exam)}`
                : "Sin examen objetivo"}
            </span>
          </div>
        </section>
      )}

      {error && <ErrorPanel message={error} />}

      {session && (
        <>
          <section className="panel session-progress">
            <div className="session-progress__head">
              <div>
                <h2>
                  Paso {Math.min(stepIndex + 1, plan.length)} de {plan.length}
                </h2>
                <p className="muted">
                  {session.level_code} · sesión iniciada{" "}
                  {session.started_at ? new Date(session.started_at).toLocaleTimeString() : "—"}
                </p>
              </div>
              <div className="chip-row">
                <Badge tone="success">{totals.correct} correctas</Badge>
                <Badge tone="neutral">
                  {totals.total} respuestas · {percent(totals.total ? totals.correct / totals.total : 0)}
                </Badge>
                {totals.skipped > 0 && <Badge tone="warning">{totals.skipped} omitidas</Badge>}
              </div>
            </div>
            <ol className="session-steps">
              {plan.map((entry, index) => {
                const outcome = outcomes.find((item) => item.step.position === entry.position);
                return (
                  <li
                    key={`${entry.kind}-${entry.position}`}
                    className={`session-step ${index === stepIndex ? "is-current" : ""} ${
                      outcome ? "is-done" : ""
                    }`}
                  >
                    <span className="session-step__number">{entry.position}</span>
                    <div className="session-step__body">
                      <strong>{entry.topic_name}</strong>
                      <span className="muted">
                        {exerciseLabel(entry.exercise_type)} · {reasonLabel(entry.reason)}
                      </span>
                    </div>
                    {outcome && !outcome.skipped && (
                      <Badge tone={outcome.correct === outcome.total ? "success" : "warning"}>
                        {outcome.correct}/{outcome.total}
                      </Badge>
                    )}
                    {outcome?.skipped && <Badge tone="neutral">Omitido</Badge>}
                  </li>
                );
              })}
            </ol>
          </section>

          {finished ? (
            <section className="panel panel--accent">
              <h2>Sesión completada</h2>
              <p>
                {totals.correct} de {totals.total} respuestas correctas en {totals.completed}{" "}
                {totals.completed === 1 ? "paso" : "pasos"}. Los errores ya están en tu banco de
                errores y el calendario de repaso se ha actualizado.
              </p>
              <div className="button-row">
                <button type="button" className="button" onClick={reset}>
                  Empezar otra sesión
                </button>
                <Link to="/statistics" className="button button--secondary">
                  Ver estadísticas
                </Link>
                <Link to="/errors" className="button button--secondary">
                  Revisar errores
                </Link>
              </div>
            </section>
          ) : (
            <>
              {step && (
                <section className="panel">
                  <div className="exercise-intro__meta">
                    <Badge tone={reasonTone(step.reason)}>{reasonLabel(step.reason)}</Badge>
                    <span className="muted">
                      {step.topic_name} · {exerciseLabel(step.exercise_type)}
                      {step.attempts > 0 ? ` · ${percent(step.mastery)} de dominio` : " · primera vez"}
                    </span>
                  </div>
                </section>
              )}

              {busy && !exercise && <Loading label="Generando este paso…" />}

              {!busy && !exercise && step && (
                <section className="panel">
                  <p className="muted">
                    No se pudo generar este paso. Puedes omitirlo y seguir con el resto de la
                    sesión.
                  </p>
                  <div className="button-row">
                    <button type="button" className="button button--secondary" onClick={skipStep}>
                      Omitir este paso
                    </button>
                    <button
                      type="button"
                      className="button button--secondary"
                      onClick={() => void loadStep(session, stepIndex)}
                    >
                      Reintentar
                    </button>
                  </div>
                </section>
              )}

              {exercise && (
                <form
                  className="exercise-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void submit();
                  }}
                >
                  <section className="panel">
                    <h2>{exercise.title}</h2>
                    {exercise.context && <p className="context-text">{exercise.context}</p>}
                    <p className="instructions">{exercise.instructions}</p>
                  </section>

                  {result && (
                    <section
                      className={`score-banner ${
                        result.percentage === 100
                          ? "score-banner--perfect"
                          : result.percentage >= 60
                            ? "score-banner--good"
                            : "score-banner--low"
                      }`}
                    >
                      <div>
                        <span className="score-banner__label">Puntuación del paso</span>
                        <strong>
                          {result.score} / {result.max_score} · {result.percentage}%
                        </strong>
                      </div>
                      <span>
                        {result.correct_count} de {result.item_count} correctas
                      </span>
                    </section>
                  )}

                  {exercise.items.map((item) => {
                    const outcome = result?.results.find((entry) => entry.item_id === item.id);
                    const itemClass = outcome
                      ? outcome.is_correct
                        ? "item-card item-card--correct"
                        : "item-card item-card--incorrect"
                      : "item-card";
                    return (
                      <article key={item.id} className={itemClass}>
                        <div className="item-card__head">
                          <span className="item-number">{item.position}</span>
                          <p className="item-prompt">{item.prompt}</p>
                          {item.metadata?.key_word ? (
                            <Badge tone="warning">Palabra: {String(item.metadata.key_word)}</Badge>
                          ) : null}
                        </div>

                        {item.options.length > 0 ? (
                          <fieldset className="options" disabled={Boolean(result)}>
                            <legend className="sr-only">Elige una opción</legend>
                            {item.options.map((option, index) => {
                              const inputId = `${item.id}-${index}`;
                              return (
                                <label key={inputId} htmlFor={inputId} className="option">
                                  <input
                                    id={inputId}
                                    type="radio"
                                    name={`item-${item.id}`}
                                    value={option}
                                    checked={(answers[item.id] ?? "") === option}
                                    onChange={() =>
                                      setAnswers((previous) => ({ ...previous, [item.id]: option }))
                                    }
                                  />
                                  <span className="option__letter">{LETTERS[index]}</span>
                                  <span>{option}</span>
                                </label>
                              );
                            })}
                          </fieldset>
                        ) : (
                          <label className="field">
                            <span>Tu respuesta</span>
                            <input
                              type="text"
                              value={answers[item.id] ?? ""}
                              disabled={Boolean(result)}
                              autoComplete="off"
                              spellCheck={false}
                              placeholder="Escribe las palabras que faltan"
                              onChange={(event) =>
                                setAnswers((previous) => ({
                                  ...previous,
                                  [item.id]: event.target.value,
                                }))
                              }
                            />
                          </label>
                        )}

                        {outcome && (
                          <div
                            className={`feedback feedback--${
                              outcome.is_correct ? "correct" : "incorrect"
                            }`}
                          >
                            <strong>{outcome.is_correct ? "Correcto" : "Incorrecto"}</strong>
                            {!outcome.is_correct && outcome.correct_answers.length > 0 && (
                              <p>
                                Respuesta correcta: <strong>{outcome.correct_answers[0]}</strong>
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
                      {exercise.items.filter((item) => (answers[item.id] ?? "").trim()).length} de{" "}
                      {exercise.items.length} respondidas
                    </span>
                    {result ? (
                      <button type="button" className="button" onClick={() => void next()} disabled={busy}>
                        {stepIndex + 1 < plan.length ? "Siguiente paso" : "Terminar sesión"}
                      </button>
                    ) : (
                      <button type="submit" className="button" disabled={!allAnswered || busy}>
                        {busy ? "Corrigiendo…" : "Enviar respuestas"}
                      </button>
                    )}
                  </div>
                </form>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
