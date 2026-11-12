import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, DifficultyDots, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { ApiError, api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import type { Exercise, SubmissionResult, TopicDetail } from "../../types";
import { categoryLabel } from "../../utils/format";

const LETTERS = "ABCDEFGH";

function formatElapsed(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60)
    .toString()
    .padStart(2, "0");
  const seconds = (totalSeconds % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}

function detailMessage(detail: unknown): string | null {
  if (detail && typeof detail === "object" && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  return null;
}

export function PracticePage() {
  const { topicId } = useParams<{ topicId: string }>();
  const { level } = useLevel();

  const topicState = useAsync<TopicDetail | null>(
    () => (topicId ? api.topic(topicId) : Promise.resolve(null)),
    [topicId],
  );

  const [exercise, setExercise] = useState<Exercise | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [generating, setGenerating] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [errorDetail, setErrorDetail] = useState<unknown>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    setExercise(null);
    setAnswers({});
    setResult(null);
    setError(null);
    setErrorStatus(null);
    setErrorDetail(null);
    setSessionId(null);
    setElapsed(0);
  }, [topicId, level]);

  useEffect(() => {
    if (!exercise || result) return;
    const handle = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => window.clearInterval(handle);
  }, [exercise, result]);

  useEffect(() => {
    if (!exercise || result) return;
    window.localStorage.setItem(`cambridge:draft:${exercise.id}`, JSON.stringify(answers));
  }, [answers, exercise, result]);

  const resultByItem = useMemo(() => {
    const map = new Map<string, SubmissionResult["results"][number]>();
    result?.results.forEach((entry) => map.set(entry.item_id, entry));
    return map;
  }, [result]);

  const allAnswered = Boolean(
    exercise &&
      exercise.items.every((item) => (answers[item.id] ?? "").trim().length > 0),
  );
  const answeredCount = exercise
    ? exercise.items.filter((item) => (answers[item.id] ?? "").trim().length > 0).length
    : 0;

  async function generate() {
    if (!topicId) return;
    setGenerating(true);
    setError(null);
    setErrorStatus(null);
    setErrorDetail(null);
    setResult(null);
    setAnswers({});
    setElapsed(0);
    try {
      const generated = await api.generateExercise({ level, topic_id: topicId });
      setExercise(generated);
      const draft = window.localStorage.getItem(`cambridge:draft:${generated.id}`);
      if (draft) {
        try {
          setAnswers(JSON.parse(draft) as Record<string, string>);
        } catch {
          setAnswers({});
        }
      }
      setSessionId(null);
      api
        .createSession({
          mode: "TOPIC",
          level,
          meta: { topic_id: topicId, exercise_id: generated.id },
        })
        .then((session) => setSessionId(session.id))
        .catch(() => undefined);
    } catch (caught) {
      const apiError = caught instanceof ApiError ? caught : null;
      setError(caught instanceof Error ? caught.message : "Could not generate an exercise");
      setErrorStatus(apiError?.status ?? null);
      setErrorDetail(apiError?.detail ?? null);
    } finally {
      setGenerating(false);
    }
  }

  async function submit() {
    if (!exercise) return;
    setSubmitting(true);
    setError(null);
    setErrorStatus(null);
    setErrorDetail(null);
    try {
      let currentSession = sessionId;
      if (!currentSession && topicId) {
        try {
          const session = await api.createSession({
            mode: "TOPIC",
            level,
            meta: { topic_id: topicId, exercise_id: exercise.id },
          });
          currentSession = session.id;
          setSessionId(currentSession);
        } catch {
          currentSession = null;
        }
      }

      const submission = await api.submitAttempts(
        exercise.id,
        exercise.items.map((item) => ({ item_id: item.id, answer: answers[item.id] ?? "" })),
        currentSession,
      );
      setResult(submission);
      playOutcome(submission.results);
      window.localStorage.removeItem(`cambridge:draft:${exercise.id}`);
      if (currentSession) {
        api.finishSession(currentSession).catch(() => undefined);
      }
    } catch (caught) {
      const apiError = caught instanceof ApiError ? caught : null;
      setError(caught instanceof Error ? caught.message : "Could not submit your answers");
      setErrorStatus(apiError?.status ?? null);
      setErrorDetail(apiError?.detail ?? null);
    } finally {
      setSubmitting(false);
    }
  }

  function practiseAgain() {
    setExercise(null);
    setResult(null);
    setAnswers({});
    setError(null);
    setErrorStatus(null);
    setErrorDetail(null);
    void generate();
  }

  const topic = topicState.data;
  const unavailableTopics =
    errorDetail && typeof errorDetail === "object" && "available_topics" in errorDetail
      ? ((errorDetail as { available_topics: unknown }).available_topics as string[])
      : null;

  return (
    <div className="stack">
      <Link to="/practice" className="text-link">
        ← Back to topics
      </Link>

      <PageHeader
        title={topic?.name ?? topicId ?? "Practice"}
        subtitle={
          exercise
            ? `${exercise.level} · ${categoryLabel(exercise.skill)} · ${categoryLabel(
                exercise.exercise_type,
              )}${exercise.part ? ` · Part ${exercise.part}` : ""}`
            : `A ${level} exercise will be generated and validated before you see it.`
        }
        actions={
          exercise && !result ? (
            <span className="timer" aria-label="Elapsed time">
              {formatElapsed(elapsed)}
            </span>
          ) : undefined
        }
      />

      {error && (
        <ErrorPanel
          message={error}
          onRetry={errorStatus === 503 || errorStatus === 400 ? undefined : generate}
        />
      )}

      {errorStatus === 503 && unavailableTopics && (
        <div className="panel panel--accent">
          <h2>This topic has no verified exercise yet</h2>
          <p className="muted">
            The offline bank currently covers: {unavailableTopics.join(", ")}.
          </p>
          <div className="button-row">
            <Link to="/practice" className="button">
              Choose a covered topic
            </Link>
            <Link to="/settings" className="button button--secondary">
              Check configuration
            </Link>
          </div>
        </div>
      )}

      {!exercise && !generating && (
        <section className="panel panel--accent">
          <h2>{topic?.name ?? "Generate an exercise"}</h2>
          {topicState.loading && <Loading label="Loading topic details…" />}
          {topic && (
            <>
              <p>{topic.description}</p>
              <div className="chip-row">
                <Badge tone="info">{categoryLabel(topic.category)}</Badge>
                <DifficultyDots value={topic.difficulty} />
              </div>
              <p className="muted">
                The generator selects the level focus, creates a structured exercise, validates the
                answer key and explanations, and only then shows it to you.
              </p>
            </>
          )}
          <button type="button" className="button" onClick={() => void generate()}>
            Generate exercise
          </button>
        </section>
      )}

      {generating && <Loading label="Generating and validating your exercise…" />}

      {exercise && (
        <div className="stack">
          <section className="panel exercise-intro">
            <div className="exercise-intro__meta">
              <Badge tone={exercise.source === "CURATED" ? "neutral" : "info"}>
                {exercise.source === "CURATED" ? "Verified bank" : "AI generated"}
              </Badge>
              <DifficultyDots value={exercise.difficulty} />
              <span className="muted">
                {exercise.items.length} question{exercise.items.length === 1 ? "" : "s"} ·{" "}
                {exercise.provider}
              </span>
            </div>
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
                <span className="score-banner__label">Your score</span>
                <strong>
                  {result.score} / {result.max_score} · {result.percentage}%
                </strong>
              </div>
              <span>
                {result.correct_count} of {result.item_count} correct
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
              const outcome = resultByItem.get(item.id);
              const itemClass = outcome
                ? outcome.is_correct
                  ? "item-card item-card--correct"
                  : "item-card item-card--incorrect"
                : "item-card";
              const keyWord = item.metadata.key_word ? String(item.metadata.key_word) : null;

              return (
                <article key={item.id} className={itemClass}>
                  <div className="item-card__head">
                    <span className="item-number">{item.position}</span>
                    <p className="item-prompt">{item.prompt}</p>
                    {keyWord && <Badge tone="warning">Key word: {keyWord}</Badge>}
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
                              onChange={() => setAnswers((previous) => ({ ...previous, [item.id]: option }))}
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
                          setAnswers((previous) => ({ ...previous, [item.id]: event.target.value }))
                        }
                      />
                    </label>
                  )}

                  {outcome && (
                    <div
                      className={`feedback feedback--${outcome.is_correct ? "correct" : "incorrect"}`}
                    >
                      <strong>{outcome.is_correct ? "Correct" : "Incorrect"}</strong>
                      {!outcome.is_correct && outcome.correct_answers.length > 0 && (
                        <p>
                          Correct answer: <strong>{outcome.correct_answers[0]}</strong>
                          {outcome.correct_answers.length > 1 && (
                            <span className="muted">
                              {" "}
                              (also accepted: {outcome.correct_answers.slice(1).join(", ")})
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

            {error && <ErrorPanel message={detailMessage(errorDetail) ?? error} />}

            <div className="exercise-actions">
              <span className="muted">
                {answeredCount} of {exercise.items.length} answered
              </span>
              {result ? (
                <button type="button" className="button" onClick={practiseAgain}>
                  New exercise
                </button>
              ) : (
                <button
                  type="submit"
                  className="button"
                  disabled={!allAnswered || submitting}
                  title={allAnswered ? undefined : "Answer every question first"}
                >
                  {submitting ? "Correcting…" : "Submit answers"}
                </button>
              )}
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
