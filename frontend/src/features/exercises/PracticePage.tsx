import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, DifficultyDots, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { levelCefr, levelLanguage, useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { ApiError, api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import type { Exercise, SubmissionResult, TopicDetail } from "../../types";
import { categoryLabel, exerciseLabel } from "../../utils/format";
import { guideNeighbours, orderedGuideBlocks } from "../../utils/guide";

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
  // Two ways in: a catalogue topic (/practice/:topicId) or a lesson block
  // (/practice/guide/:level/:slug). A block may have no catalogue topic at all,
  // which is why it cannot just be another topic id.
  const { topicId, level: routeLevel, slug } = useParams<{
    topicId?: string;
    level?: string;
    slug?: string;
  }>();
  const { level: contextLevel, language: headerLanguage } = useLevel();
  const guideMode = Boolean(routeLevel && slug);
  // The lesson's level wins: the block belongs to the level that was read, and
  // the level chip in the header may have moved since.
  const level = routeLevel ?? contextLevel;
  // A block's language comes from its own level key, not from the header. A
  // Norwegian block opened while English is selected used to ask for
  // `language=en`, which the backend rejects: the header is where the learner is
  // browsing, not what the block is written in.
  const language = guideMode ? levelLanguage(level) : headerLanguage;

  const topicState = useAsync<TopicDetail | null>(
    () => (topicId ? api.topic(topicId) : Promise.resolve(null)),
    [topicId],
  );

  // The block's name and category, so the page is titled with the grammar the
  // learner opened instead of with a slug.
  const blockState = useAsync(
    () =>
      guideMode
        ? api.guideBlock(level, slug as string, language)
        : Promise.resolve(null),
    [guideMode, level, slug, language],
  );

  // The syllabus, only in lesson mode: it is what "the next lesson" means.
  // Practice from a catalogue topic has no place in that order, so it does not
  // fetch the guide at all.
  const guideState = useAsync(
    () => (guideMode ? api.guideLessons({ language, level }) : Promise.resolve(null)),
    [guideMode, level, language],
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
  // The format the learner picked, or null before the block says which formats
  // exist. It is part of the reset key: a different format is a different
  // exercise, not the same one re-rendered.
  const [exerciseType, setExerciseType] = useState<string | null>(null);

  useEffect(() => {
    setExercise(null);
    setAnswers({});
    setResult(null);
    setError(null);
    setErrorStatus(null);
    setErrorDetail(null);
    setSessionId(null);
    setElapsed(0);
  }, [topicId, level, slug, exerciseType]);

  // The block decides which formats exist. Defaulting to the first keeps the
  // chip row honest: it shows the format that was actually requested, rather
  // than an invisible "auto" the learner cannot see.
  useEffect(() => {
    const options = blockState.data?.exercise_types ?? [];
    if (options.length === 0) return;
    setExerciseType((previous) => (previous && options.includes(previous) ? previous : options[0]));
  }, [blockState.data]);

  // Practice started from a lesson generates its exercise on arrival: the
  // learner has just read the theory and the next step is to use it. Without
  // this, the screen offered a button that looked like the lesson had failed.
  // The ref keeps it to one call per block, so re-renders and the block fetch
  // settling cannot each start their own exercise.
  const autoStarted = useRef<string | null>(null);
  useEffect(() => {
    if (!guideMode || !slug) return;
    // Wait for the format: the first render has none, and generating now would
    // start one exercise with the default and restart it when the block's list
    // arrives, paying for two.
    if (!exerciseType) return;
    const key = `${level}:${slug}:${exerciseType}`;
    if (autoStarted.current === key) return;
    if (exercise || generating || error) return;
    // Wait for the block, so the page is titled before the spinner appears.
    if (!blockState.data) return;
    autoStarted.current = key;
    void generate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [guideMode, level, slug, exerciseType, blockState.data, exercise, generating, error]);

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

  // Where this block sits in the course, and what comes after it. Computed from
  // the same helper the lessons screen uses, so both screens agree.
  const neighbours = useMemo(
    () => guideNeighbours(orderedGuideBlocks(guideState.data), level, slug ?? ""),
    [guideState.data, level, slug],
  );

  const allAnswered = Boolean(
    exercise &&
      exercise.items.every((item) => (answers[item.id] ?? "").trim().length > 0),
  );
  const answeredCount = exercise
    ? exercise.items.filter((item) => (answers[item.id] ?? "").trim().length > 0).length
    : 0;

  async function generate() {
    if (!topicId && !guideMode) return;
    setGenerating(true);
    setError(null);
    setErrorStatus(null);
    setErrorDetail(null);
    setResult(null);
    setAnswers({});
    setElapsed(0);
    try {
      const generated = guideMode
        ? await api.guidePractice(level, slug as string, language, exerciseType ?? undefined)
        : await api.generateExercise({ level, topic_id: topicId as string });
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
          meta: guideMode
            ? { guide_block: `${level}:${slug}`, exercise_id: generated.id }
            : { topic_id: topicId, exercise_id: generated.id },
        })
        .then((session) => setSessionId(session.id))
        .catch(() => undefined);
    } catch (caught) {
      const apiError = caught instanceof ApiError ? caught : null;
      setError(caught instanceof Error ? caught.message : "No se pudo generar un ejercicio");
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
      if (!currentSession && (topicId || guideMode)) {
        try {
          const session = await api.createSession({
            mode: "TOPIC",
            level,
            meta: guideMode
              ? { guide_block: `${level}:${slug}`, exercise_id: exercise.id }
              : { topic_id: topicId, exercise_id: exercise.id },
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
      setError(caught instanceof Error ? caught.message : "No se pudieron enviar tus respuestas");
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

  // "Read this first": the lesson behind this topic at this level, if one has
  // been authored. It is offered *before* the exercise because the exercise
  // assumes exactly this theory.
  const lessonState = useAsync(
    () => (topicId ? api.lessonForTopic(level, topicId) : Promise.resolve(null)),
    [level, topicId],
  );
  const lesson = lessonState.data?.lesson ?? null;

  const topic = topicState.data;
  const block = blockState.data;
  const pageTitle = guideMode
    ? (block?.topic ?? slug ?? "Práctica")
    : (topic?.name ?? topicId ?? "Práctica");
  const unavailableTopics =
    errorDetail && typeof errorDetail === "object" && "available_topics" in errorDetail
      ? ((errorDetail as { available_topics: unknown }).available_topics as string[])
      : null;

  return (
    <div className="stack">
      <Link to={guideMode ? `/lessons?block=${level}:${slug}` : "/practice"} className="text-link">
        {guideMode ? "← Volver a la explicación" : "← Volver a los temas"}
      </Link>

      <PageHeader
        title={pageTitle}
        subtitle={
          exercise
            // The band, not the internal key: "NO:A2" leaked into the header
            // once a second language existed.
            ? `${levelCefr(exercise.level)} · ${categoryLabel(exercise.skill)} · ${exerciseLabel(
                exercise.exercise_type,
              )}${exercise.part ? ` · Part ${exercise.part}` : ""}`
            : `Se generará un ejercicio de ${levelCefr(level)} y se validará antes de mostrártelo.`
        }
        actions={
          exercise && !result ? (
            <span className="timer" aria-label="Tiempo transcurrido">
              {formatElapsed(elapsed)}
            </span>
          ) : undefined
        }
      />

      {/* A lesson can be practised in more than one format; the block says which
          ones the provider can actually generate. Hidden once the answers are
          corrected: switching would throw away the correction in progress. */}
      {guideMode && !result && (block?.exercise_types?.length ?? 0) > 1 && (
        <div className="chip-row" role="group" aria-label="Formato del ejercicio">
          <span className="muted">Formato:</span>
          {(block?.exercise_types ?? []).map((format) => (
            <button
              key={format}
              type="button"
              className={format === exerciseType ? "chip chip--on" : "chip"}
              aria-pressed={format === exerciseType}
              onClick={() => setExerciseType(format)}
              disabled={generating}
              title={`Generar el ejercicio en formato ${exerciseLabel(format).toLowerCase()}`}
            >
              {exerciseLabel(format)}
            </button>
          ))}
        </div>
      )}

      {error && (
        <ErrorPanel
          message={error}
          onRetry={errorStatus === 503 || errorStatus === 400 ? undefined : generate}
        />
      )}

      {errorStatus === 503 && unavailableTopics && (
        <div className="panel panel--accent">
          <h2>Este tema aún no tiene ejercicio verificado</h2>
          <p className="muted">
            El banco local cubre ahora mismo: {unavailableTopics.join(", ")}.
          </p>
          <div className="button-row">
            <Link to="/practice" className="button">
              Elegir un tema cubierto
            </Link>
            <Link to="/settings" className="button button--secondary">
              Revisar la configuración
            </Link>
          </div>
        </div>
      )}

      {!exercise && !generating && (
        <section className="panel panel--accent">
          <h2>{pageTitle}</h2>
          {topicState.loading && <Loading label="Cargando el tema…" />}
          {guideMode && block && (
            <>
              <p className="muted">
                Ejercicio sobre <strong>{block.topic}</strong>
                {block.category ? ` · ${block.category}` : ""} · {levelCefr(level)}
              </p>
              {block.subtopics.length > 0 && (
                <div className="chip-row">
                  {block.subtopics.map((subtopic) => (
                    <Badge key={subtopic} tone="neutral">
                      {subtopic}
                    </Badge>
                  ))}
                </div>
              )}
              {block.subtopics.length === 0 && block.description && (
                <p className="muted">{block.description}</p>
              )}
              {!block.topic_id && (
                <p className="muted">
                  Este bloque no tiene un tema equivalente en el catálogo de ejercicios, así que el
                  ejercicio se genera directamente a partir del bloque.
                </p>
              )}
            </>
          )}
          {topic && (
            <>
              <p>{topic.description}</p>
              <div className="chip-row">
                <Badge tone="info">{categoryLabel(topic.category)}</Badge>
                {/* Same tag as the list: this exercise either has a lesson
                    behind it or it is extra practice. */}
                <Badge tone={topic.has_lesson ? "success" : "neutral"}>
                  {topic.has_lesson ? "Lesson" : "Extra"}
                </Badge>
                <DifficultyDots value={topic.difficulty} />
              </div>
              <p className="muted">
                El generador elige el foco del nivel, crea un ejercicio estructurado, valida la
                clave de respuestas y las explicaciones, y solo entonces te lo muestra.
              </p>
            </>
          )}

          {lesson && (
            <div className="notice notice--info">
              <strong>Lee la teoría antes de empezar</strong>
              <p>
                Este tema tiene una lección de {lesson.estimated_minutes} minutos que explica lo
                que el ejercicio da por sabido: <em>{lesson.title}</em>.
              </p>
              <Link to={`/lessons?lesson=${lesson.slug}`} className="button button--small">
                Leer la lección
              </Link>
            </div>
          )}
          {!guideMode && (
            <button type="button" className="button" onClick={() => void generate()}>
              Generar ejercicio
            </button>
          )}
        </section>
      )}

      {generating && <Loading label="Generando y validando tu ejercicio…" />}

      {exercise && (
        <div className="stack">
          <section className="panel exercise-intro">
            <div className="exercise-intro__meta">
              <Badge tone={exercise.source === "CURATED" ? "neutral" : "info"}>
                {exercise.source === "CURATED" ? "Banco verificado" : "Generado por IA"}
              </Badge>
              <DifficultyDots value={exercise.difficulty} />
              <span className="muted">
                {exercise.items.length} {exercise.items.length === 1 ? "pregunta" : "preguntas"} ·{" "}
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
                <span className="score-banner__label">Tu puntuación</span>
                <strong>
                  {result.score} / {result.max_score} · {result.percentage}%
                </strong>
              </div>
              <span>
                {result.correct_count} de {result.item_count} correctas
                {guideMode && neighbours.position > 0 && (
                  <> · bloque {neighbours.position} de {neighbours.total}</>
                )}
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
              // Only shown once the answer has been submitted: announcing a
              // contrast item in the prompt would give the trick away.
              const contrastWith = item.metadata.tests_contrast
                ? String(item.metadata.contrast_with ?? "otra forma")
                : null;

              return (
                <article key={item.id} className={itemClass}>
                  <div className="item-card__head">
                    <span className="item-number">{item.position}</span>
                    <p className="item-prompt">{item.prompt}</p>
                    {keyWord && <Badge tone="warning">Palabra clave: {keyWord}</Badge>}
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
                      <span>Tu respuesta</span>
                      <input
                        type="text"
                        value={answers[item.id] ?? ""}
                        disabled={Boolean(result)}
                        autoComplete="off"
                        spellCheck={false}
                        placeholder="Escribe las palabras que faltan"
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
                      {contrastWith && (
                        <p className="muted">
                          Pregunta de contraste: aquí la respuesta es {contrastWith}, no la forma
                          que enseña la lección.
                        </p>
                      )}
                    </div>
                  )}
                </article>
              );
            })}

            {error && <ErrorPanel message={detailMessage(errorDetail) ?? error} />}

            <div className="exercise-actions">
              <span className="muted">
                {answeredCount} de {exercise.items.length} respondidas
              </span>
              {result ? (
                guideMode ? (
                  <div className="button-row">
                    <button
                      type="button"
                      className="button button--secondary"
                      onClick={practiseAgain}
                    >
                      Repetir este bloque
                    </button>
                    {neighbours.next ? (
                      // The button continues the course, so it opens the next
                      // block's theory: reading it is the step before practising
                      // it, and the theory page already offers "Practicar".
                      <Link
                        to={`/lessons?block=${encodeURIComponent(
                          neighbours.next.level,
                        )}:${encodeURIComponent(neighbours.next.slug)}`}
                        className="button"
                      >
                        Siguiente lección: {neighbours.next.topic} →
                      </Link>
                    ) : (
                      // End of the level: do not jump into another level on its
                      // own. Going back to the syllabus lets the learner choose.
                      <Link to="/lessons" className="button">
                        Volver al temario
                      </Link>
                    )}
                  </div>
                ) : (
                  <button type="button" className="button" onClick={practiseAgain}>
                    Nuevo ejercicio
                  </button>
                )
              ) : (
                <button
                  type="submit"
                  className="button"
                  disabled={!allAnswered || submitting}
                  title={allAnswered ? undefined : "Responde todas las preguntas primero"}
                >
                  {submitting ? "Corrigiendo…" : "Enviar respuestas"}
                </button>
              )}
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
