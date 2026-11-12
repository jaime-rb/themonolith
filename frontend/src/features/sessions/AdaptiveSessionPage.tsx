import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useProfile } from "../../context/ProfileContext";
import { ApiError, api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import type { Exercise, PlanStep, StudySession, SubmissionResult } from "../../types";
import { categoryLabel, percent, reasonLabel, reasonTone } from "../../utils/format";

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
      const generated = await api.generateExercise({
        level: nextSession.level_code ?? level,
        topic_id: target.topic_id,
        exercise_type: target.exercise_type,
      });
      setExercise(generated);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Could not generate this step";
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
            : "Could not start the session";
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
      setError(caught instanceof Error ? caught.message : "Could not submit your answers");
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
      setError(caught instanceof Error ? caught.message : "Could not finish the session");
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
        title="Adaptive session"
        subtitle={`A short sequence chosen from your ${level} evidence: due reviews first, then weak topics, then new content.`}
        actions={
          <Link to="/practice" className="button button--secondary">
            Choose a single topic
          </Link>
        }
      />

      {!session && (
        <section className="panel panel--accent">
          <h2>Build a session</h2>
          <p>
            Steps are selected from your mastery, spaced-repetition schedule and recent errors. Each
            step uses a format the current provider can generate.
          </p>
          <div className="filters filters--compact">
            <label className="field">
              <span>Steps</span>
              <select value={size} onChange={(event) => setSize(Number(event.target.value))}>
                {SIZES.map((value) => (
                  <option key={value} value={value}>
                    {value} steps
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="button-row">
            <button type="button" className="button" onClick={() => void start()} disabled={busy}>
              {busy ? "Planning…" : "Start session"}
            </button>
            <span className="muted">
              {profile?.target_exam
                ? `Preparing towards ${profile.target_exam.replace("_", " ").toLowerCase()}`
                : "No exam goal selected"}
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
                  Step {Math.min(stepIndex + 1, plan.length)} of {plan.length}
                </h2>
                <p className="muted">
                  {session.level_code} · session started{" "}
                  {session.started_at ? new Date(session.started_at).toLocaleTimeString() : "—"}
                </p>
              </div>
              <div className="chip-row">
                <Badge tone="success">{totals.correct} correct</Badge>
                <Badge tone="neutral">
                  {totals.total} answers · {percent(totals.total ? totals.correct / totals.total : 0)}
                </Badge>
                {totals.skipped > 0 && <Badge tone="warning">{totals.skipped} skipped</Badge>}
              </div>
            </div>
            <ol className="session-steps">
              {plan.map((entry, index) => {
                const outcome = outcomes.find((item) => item.step.position === entry.position);
                return (
                  <li
                    key={entry.topic_id}
                    className={`session-step ${index === stepIndex ? "is-current" : ""} ${
                      outcome ? "is-done" : ""
                    }`}
                  >
                    <span className="session-step__number">{entry.position}</span>
                    <div className="session-step__body">
                      <strong>{entry.topic_name}</strong>
                      <span className="muted">
                        {categoryLabel(entry.exercise_type)} · {reasonLabel(entry.reason)}
                      </span>
                    </div>
                    {outcome && !outcome.skipped && (
                      <Badge tone={outcome.correct === outcome.total ? "success" : "warning"}>
                        {outcome.correct}/{outcome.total}
                      </Badge>
                    )}
                    {outcome?.skipped && <Badge tone="neutral">Skipped</Badge>}
                  </li>
                );
              })}
            </ol>
          </section>

          {finished ? (
            <section className="panel panel--accent">
              <h2>Session complete</h2>
              <p>
                {totals.correct} of {totals.total} answers correct across {totals.completed} step
                {totals.completed === 1 ? "" : "s"}. Errors are already in your error bank and the
                review schedule has been updated.
              </p>
              <div className="button-row">
                <button type="button" className="button" onClick={reset}>
                  Start another session
                </button>
                <Link to="/statistics" className="button button--secondary">
                  See statistics
                </Link>
                <Link to="/errors" className="button button--secondary">
                  Review errors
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
                      {step.topic_name} · {categoryLabel(step.exercise_type)}
                      {step.attempts > 0 ? ` · ${percent(step.mastery)} mastery` : " · first time"}
                    </span>
                  </div>
                </section>
              )}

              {busy && !exercise && <Loading label="Generating this step…" />}

              {!busy && !exercise && step && (
                <section className="panel">
                  <p className="muted">
                    This step could not be generated. You can skip it and continue with the rest of
                    the session.
                  </p>
                  <div className="button-row">
                    <button type="button" className="button button--secondary" onClick={skipStep}>
                      Skip this step
                    </button>
                    <button
                      type="button"
                      className="button button--secondary"
                      onClick={() => void loadStep(session, stepIndex)}
                    >
                      Try again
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
                        <span className="score-banner__label">Step score</span>
                        <strong>
                          {result.score} / {result.max_score} · {result.percentage}%
                        </strong>
                      </div>
                      <span>
                        {result.correct_count} of {result.item_count} correct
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
                        </div>

                        {item.options.length > 0 ? (
                          <fieldset className="options" disabled={Boolean(result)}>
                            <legend className="sr-only">Choose one option</legend>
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
                            <span>Your answer</span>
                            <input
                              type="text"
                              value={answers[item.id] ?? ""}
                              disabled={Boolean(result)}
                              autoComplete="off"
                              spellCheck={false}
                              placeholder="Type the missing words"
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
                            <strong>{outcome.is_correct ? "Correct" : "Incorrect"}</strong>
                            {!outcome.is_correct && outcome.correct_answers.length > 0 && (
                              <p>
                                Correct answer: <strong>{outcome.correct_answers[0]}</strong>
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
                      {exercise.items.filter((item) => (answers[item.id] ?? "").trim()).length} of{" "}
                      {exercise.items.length} answered
                    </span>
                    {result ? (
                      <button type="button" className="button" onClick={() => void next()} disabled={busy}>
                        {stepIndex + 1 < plan.length ? "Next step" : "Finish session"}
                      </button>
                    ) : (
                      <button type="submit" className="button" disabled={!allAnswered || busy}>
                        {busy ? "Correcting…" : "Submit answers"}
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
