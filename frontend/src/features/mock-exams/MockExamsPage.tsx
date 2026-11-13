import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import type {
  MockExam,
  MockExamReport,
  MockExamResultRow,
  MockExamSection,
} from "../../types";

const LETTERS = "ABCDEFGH";

const SKILL_LABEL: Record<string, string> = {
  USE_OF_ENGLISH: "Reading y Use of English",
  READING: "Reading",
  LISTENING: "Listening",
  WRITING: "Writing",
  SPEAKING: "Speaking",
};

const READINESS_TONE: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  likely_ready: "success",
  borderline: "warning",
  not_ready: "danger",
  unknown: "neutral",
};

const READINESS_LABEL: Record<string, string> = {
  likely_ready: "Probablemente preparado",
  borderline: "En el límite",
  not_ready: "Aún no preparado",
  unknown: "Datos insuficientes",
};

function clock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const seconds = safe % 60;
  const mm = minutes.toString().padStart(2, "0");
  const ss = seconds.toString().padStart(2, "0");
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Countdown driven by the server's deadline, not by a local stopwatch. */
function useCountdown(expiresAt: string | null, active: boolean, onExpire: () => void) {
  const [remaining, setRemaining] = useState(0);
  const firedRef = useRef(false);

  useEffect(() => {
    if (!expiresAt || !active) return;
    const deadline = new Date(expiresAt).getTime();
    firedRef.current = false;
    const tick = () => {
      const left = Math.round((deadline - Date.now()) / 1000);
      setRemaining(Math.max(0, left));
      if (left <= 0 && !firedRef.current) {
        firedRef.current = true;
        onExpire();
      }
    };
    tick();
    const handle = window.setInterval(tick, 1000);
    return () => window.clearInterval(handle);
  }, [expiresAt, active, onExpire]);

  return remaining;
}

export function MockExamsPage() {
  const { level } = useLevel();
  const sectionsState = useAsync(() => api.mockSections(level), [level]);
  const historyState = useAsync(() => api.mockExamHistory(), []);
  const readinessState = useAsync(() => api.mockExamReadiness(level), [level]);

  const [exam, setExam] = useState<MockExam | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [activePart, setActivePart] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [report, setReport] = useState<MockExam | null>(null);
  const answersRef = useRef(answers);
  answersRef.current = answers;

  const openExam = useCallback(async (id: string) => {
    setBusy(true);
    setError(null);
    try {
      const loaded = await api.mockExam(id);
      setExam(loaded);
      setAnswers(loaded.answers ?? {});
      setActivePart(loaded.content?.[0]?.part ?? null);
      setReport(loaded.graded ? loaded : null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo abrir el examen");
    } finally {
      setBusy(false);
    }
  }, []);

  const submit = useCallback(
    async (auto = false) => {
      if (!exam) return;
      setBusy(true);
      setError(null);
      try {
        const finished = await api.submitMockExam(exam.id, answersRef.current);
        setReport(finished);
        playOutcome(finished.results ?? []);
        setExam(finished);
        historyState.reload();
        readinessState.reload();
      } catch (caught) {
        setError(
          caught instanceof Error
            ? caught.message
            : auto
              ? "Se acabó el tiempo y el examen no se pudo entregar"
              : "No se pudo entregar el examen",
        );
      } finally {
        setBusy(false);
      }
    },
    [exam, historyState, readinessState],
  );

  const onExpire = useCallback(() => {
    void submit(true);
  }, [submit]);

  const remaining = useCountdown(
    exam && exam.status === "IN_PROGRESS" ? exam.expires_at : null,
    Boolean(exam && exam.status === "IN_PROGRESS"),
    onExpire,
  );

  // Autosave: partial progress is the normal state of a timed exam, so it is
  // written as the learner answers instead of on an explicit action.
  useEffect(() => {
    if (!exam || exam.status !== "IN_PROGRESS") return;
    const handle = window.setTimeout(() => {
      void api
        .saveMockAnswers(exam.id, answers)
        .then(() => setSavedAt(new Date()))
        .catch(() => undefined);
    }, 1200);
    return () => window.clearTimeout(handle);
  }, [answers, exam]);

  async function start(skill: string) {
    setStarting(skill);
    setError(null);
    try {
      const created = await api.startMockExam(level, skill);
      setExam(created);
      setAnswers({});
      setReport(null);
      setActivePart(created.content?.[0]?.part ?? null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo empezar el examen");
    } finally {
      setStarting(null);
    }
  }

  function closeExam() {
    setExam(null);
    setReport(null);
    setAnswers({});
    setActivePart(null);
    historyState.reload();
    readinessState.reload();
  }

  const answeredCount = useMemo(() => {
    const ids = (exam?.content ?? []).flatMap((block) => block.items.map((item) => item.id));
    return ids.filter((id) => (answers[id] ?? "").trim().length > 0).length;
  }, [exam, answers]);

  const totalItems = useMemo(
    () => (exam?.content ?? []).reduce((sum, block) => sum + block.items.length, 0),
    [exam],
  );

  if (sectionsState.loading && !sectionsState.data) return <Loading label="Cargando los exámenes…" />;
  if (sectionsState.error)
    return <ErrorPanel message={sectionsState.error} onRetry={sectionsState.reload} />;

  const sections = sectionsState.data ?? [];
  const readiness = readinessState.data;
  const history = historyState.data;

  // ---------------------------------------------------------------------
  // Report view
  // ---------------------------------------------------------------------
  if (report) {
    return (
      <MockReport
        exam={report}
        onClose={closeExam}
        onRestart={() => {
          closeExam();
        }}
      />
    );
  }

  // ---------------------------------------------------------------------
  // Exam view
  // ---------------------------------------------------------------------
  if (exam) {
    const blocks = exam.content ?? [];
    const current = blocks.find((block) => block.part === activePart) ?? blocks[0];
    const lowTime = remaining > 0 && remaining <= 120;

    return (
      <div className="stack">
        <PageHeader
          title={`${exam.level} ${SKILL_LABEL[exam.skill] ?? exam.skill} mock`}
          subtitle="Examen cronometrado. Tus respuestas se guardan sobre la marcha y las claves no se muestran hasta que lo entregues."
          actions={
            <button type="button" className="button button--secondary" onClick={closeExam}>
              Leave (saves progress)
            </button>
          }
        />

        {error && <ErrorPanel message={error} />}

        <section className={`mock-timer ${lowTime ? "mock-timer--low" : ""}`}>
          <div>
            <span className="mock-timer__label">Tiempo restante</span>
            <strong className="mock-timer__value">{clock(remaining)}</strong>
          </div>
          <div className="mock-timer__meta">
            <span className="muted">
              {answeredCount} of {totalItems} answered
            </span>
            <span className="muted">
              Coverage {Math.round((exam.report.coverage ?? 0) * 100)}% of the real paper
            </span>
            <span className="muted">
              {savedAt ? `Guardado a las ${savedAt.toLocaleTimeString()}` : "Todavía sin guardar"}
            </span>
          </div>
          <button
            type="button"
            className="button"
            onClick={() => void submit()}
            disabled={busy}
          >
            {busy ? "Corrigiendo…" : "Entregar examen"}
          </button>
        </section>

        <nav className="mock-parts" aria-label="Partes del examen">
          {blocks.map((block) => {
            const answered = block.items.filter(
              (item) => (answers[item.id] ?? "").trim().length > 0,
            ).length;
            return (
              <button
                key={block.part}
                type="button"
                className={`mock-parts__tab ${block.part === current?.part ? "is-active" : ""}`}
                onClick={() => setActivePart(block.part)}
              >
                Part {block.part}
                <span className="muted">
                  {answered}/{block.items.length}
                </span>
              </button>
            );
          })}
        </nav>

        {current && (
          <section className="panel">
            <div className="exercise-intro__meta">
              <Badge tone="info">Part {current.part}</Badge>
              <span className="muted">
                {current.name} · {current.exercise_type.replace(/_/g, " ").toLowerCase()}
              </span>
            </div>
            <h2>{current.title}</h2>
            <p className="instructions">{current.instructions}</p>
            {current.context && <p className="muted">{current.context}</p>}

            {current.items.map((item) => (
              <article key={item.id} className="item-card">
                <div className="item-card__head">
                  <span className="item-number">{item.position}</span>
                  <p className="item-prompt">{item.prompt}</p>
                </div>
                {item.options.length > 0 ? (
                  <fieldset className="options">
                    <legend className="sr-only">Elige una opción</legend>
                    {item.options.map((option, index) => {
                      const inputId = `${item.id}-${index}`;
                      return (
                        <label key={inputId} htmlFor={inputId} className="option">
                          <input
                            id={inputId}
                            type="radio"
                            name={`mock-${item.id}`}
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
                      autoComplete="off"
                      spellCheck={false}
                      onChange={(event) =>
                        setAnswers((previous) => ({ ...previous, [item.id]: event.target.value }))
                      }
                    />
                  </label>
                )}
              </article>
            ))}
          </section>
        )}

        {exam.plan.some((entry) => !entry.exercise_id) && (
          <section className="panel">
            <h2>Partes no incluidas</h2>
            <p className="muted">
              These parts of the real paper are not in this mock, so the timing and the score are
              adjusted to what is here. Nothing is silently replaced.
            </p>
            <ul>
              {exam.plan
                .filter((entry) => !entry.exercise_id)
                .map((entry) => (
                  <li key={entry.part}>
                    Part {entry.part} · {entry.name}: {entry.skipped_reason}
                  </li>
                ))}
            </ul>
          </section>
        )}
      </div>
    );
  }

  // ---------------------------------------------------------------------
  // Start view
  // ---------------------------------------------------------------------
  return (
    <div className="stack">
      <PageHeader
        title="Exámenes completos"
        subtitle="Haz una sección cronometrada en condiciones de examen. El servidor lleva el reloj y las respuestas permanecen ocultas hasta que entregas."
      />

      {error && <ErrorPanel message={error} />}

      {readiness && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Preparación estimada</h2>
              <p>Indicative estimate for {readiness.level}.</p>
            </div>
            <Badge tone={READINESS_TONE[readiness.label] ?? "neutral"}>
              {READINESS_LABEL[readiness.label] ?? readiness.label}
            </Badge>
          </div>
          <dl className="facts">
            <div>
              <dt>Estimación</dt>
              <dd>{readiness.score === null ? "—" : `${readiness.score}%`}</dd>
            </div>
            <div>
              <dt>Media en exámenes</dt>
              <dd>
                {readiness.mock_average === null || readiness.mock_average === undefined
                  ? "—"
                  : `${readiness.mock_average}%`}
              </dd>
            </div>
            <div>
              <dt>Exámenes usados</dt>
              <dd>{readiness.mocks_used}</dd>
            </div>
            <div>
              <dt>Confianza</dt>
              <dd>{readiness.confidence.replace(/_/g, " ")}</dd>
            </div>
          </dl>
          <p className="muted">{readiness.note}</p>
        </section>
      )}

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Secciones</h2>
            <p>Elige una sección para hacerla. La cobertura indica qué parte del examen real está incluida.</p>
          </div>
        </div>
        {sections.length === 0 ? (
          <EmptyState title="No hay secciones para este nivel" />
        ) : (
          <div className="topic-grid">
            {sections.map((section) => (
              <MockSectionCard
                key={section.skill}
                section={section}
                busy={starting === section.skill}
                onStart={() => void start(section.skill)}
              />
            ))}
          </div>
        )}
      </section>

      {history && history.count > 0 && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Historial</h2>
              <p>Cada fila se compara con tu intento anterior en la misma sección y nivel.</p>
            </div>
            {history.best && (
              <Badge tone="success">Best {history.best.percentage}%</Badge>
            )}
          </div>
          <table className="data-table">
            <thead>
              <tr>
                <th>Cuándo</th>
                <th>Sección</th>
                <th>Puntuación</th>
                <th>Cambio</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {history.mocks.map((row) => (
                <tr key={row.id}>
                  <td>
                    {row.submitted_at ? new Date(row.submitted_at).toLocaleString() : "—"}
                    {row.timed_out && <Badge tone="warning">tiempo agotado</Badge>}
                  </td>
                  <td>
                    {row.level} · {SKILL_LABEL[row.skill] ?? row.skill}
                  </td>
                  <td>
                    {row.percentage}%
                    {row.scale_score !== null && (
                      <span className="muted"> · escala {row.scale_score}</span>
                    )}
                  </td>
                  <td>
                    {row.delta === null || row.delta === undefined ? (
                      <span className="muted">primero</span>
                    ) : (
                      <span className={row.delta >= 0 ? "delta delta--up" : "delta delta--down"}>
                        {row.delta > 0 ? "+" : ""}
                        {row.delta}
                      </span>
                    )}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="button button--small button--secondary"
                      onClick={() => void openExam(row.id)}
                      disabled={busy}
                    >
                      Abrir
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

function MockSectionCard({
  section,
  busy,
  onStart,
}: {
  section: MockExamSection;
  busy: boolean;
  onStart: () => void;
}) {
  const coverage = Math.round(section.coverage * 100);
  return (
    <article className="topic-card topic-card--static">
      <div className="topic-card__top">
        <Badge tone={section.supported ? "info" : "neutral"}>
          {SKILL_LABEL[section.skill] ?? section.skill}
        </Badge>
        {section.supported && section.duration_minutes > 0 && (
          <span className="muted">{section.duration_minutes} min</span>
        )}
      </div>
      <h3>{section.name}</h3>
      {section.supported ? (
        <>
          <p className="muted">
            {section.available_items} de {section.total_items} preguntas · {coverage}% de cobertura
          </p>
          <div className="progress-bar" aria-hidden="true">
            <span style={{ width: `${Math.max(4, coverage)}%` }} />
          </div>
          {section.parts.some((part) => !part.available) && (
            <details>
              <summary className="muted">
                {section.parts.filter((part) => !part.available).length} partes no incluidas
              </summary>
              <ul>
                {section.parts
                  .filter((part) => !part.available)
                  .map((part) => (
                    <li key={part.part}>
                      Parte {part.part} · {part.name}: {part.reason}
                    </li>
                  ))}
              </ul>
            </details>
          )}
          <div className="topic-card__footer">
            <button
              type="button"
              className="button button--small"
              onClick={onStart}
              disabled={busy || !section.available}
            >
              {busy ? "Preparando…" : "Empezar examen cronometrado"}
            </button>
          </div>
        </>
      ) : (
        <p className="muted">{section.reason}</p>
      )}
    </article>
  );
}

function MockReport({
  exam,
  onClose,
  onRestart,
}: {
  exam: MockExam;
  onClose: () => void;
  onRestart: () => void;
}) {
  const report: MockExamReport = exam.report ?? {};
  const parts = report.parts ?? [];
  const results: MockExamResultRow[] = exam.results ?? [];

  return (
    <div className="stack">
      <PageHeader
        title="Informe del examen"
        subtitle={`${exam.level} · ${SKILL_LABEL[exam.skill] ?? exam.skill}`}
        actions={
          <div className="inline-actions">
            <button type="button" className="button button--secondary" onClick={onRestart}>
              Volver a los exámenes
            </button>
            <button type="button" className="button" onClick={onClose}>
              Hecho
            </button>
          </div>
        }
      />

      <section
        className={`score-banner ${
          exam.percentage >= 70
            ? "score-banner--perfect"
            : exam.percentage >= 50
              ? "score-banner--good"
              : "score-banner--low"
        }`}
      >
        <div>
          <span className="score-banner__label">Resultado</span>
          <strong>
            {exam.score} / {exam.max_score} · {exam.percentage}%
          </strong>
        </div>
        <div>
          {exam.scale_score !== null && (
            <span className="muted">
              Scale {exam.scale_score}
              {report.scale_band ? ` (band ${report.scale_band[0]}–${report.scale_band[1]})` : ""}
            </span>
          )}
        </div>
      </section>

      <section className="panel">
        <h2>Por parte</h2>
        {parts.length === 0 ? (
          <p className="muted">No se generó el desglose por parte.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Parte</th>
                <th>Correctas</th>
                <th>Puntuación</th>
                <th>Porcentaje</th>
              </tr>
            </thead>
            <tbody>
              {parts.map((part) => (
                <tr key={part.part}>
                  <td>
                    Part {part.part} · {part.name}
                  </td>
                  <td>
                    {part.correct} / {part.total}
                  </td>
                  <td>
                    {part.score} / {part.max_score}
                  </td>
                  <td>{part.percentage}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {report.weakest_part && (
          <p className="muted">
            Weakest part: Part {report.weakest_part.part} · {report.weakest_part.name}
          </p>
        )}
      </section>

      <section className="panel">
        <h2>Condiciones</h2>
        <dl className="facts">
          <div>
            <dt>Tiempo límite</dt>
            <dd>{clock(report.time_limit_seconds ?? 0)}</dd>
          </div>
          <div>
            <dt>Tiempo empleado</dt>
            <dd>{clock(report.time_used_seconds ?? 0)}</dd>
          </div>
          <div>
            <dt>Respuestas dadas</dt>
            <dd>
              {report.answers_given ?? 0} of {report.items_marked ?? results.length}
            </dd>
          </div>
          <div>
            <dt>Tiempo agotado</dt>
            <dd>{report.timed_out ? "Yes" : "No"}</dd>
          </div>
        </dl>
        {report.disclaimer && <p className="muted">{report.disclaimer}</p>}
      </section>

      {(report.skipped_parts ?? []).length > 0 && (
        <section className="panel">
          <h2>Partes excluidas de este examen</h2>
          <ul>
            {(report.skipped_parts ?? []).map((entry) => (
              <li key={entry.part}>
                Part {entry.part}: {entry.reason}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="panel">
        <h2>Todas las preguntas</h2>
        <div className="mock-review">
          {results.map((row) => (
            <article
              key={row.item_id}
              className={`item-card ${row.is_correct ? "item-card--correct" : "item-card--incorrect"}`}
            >
              <div className="item-card__head">
                <span className="item-number">
                  {row.part}.{row.position}
                </span>
                <p className="item-prompt">{row.prompt}</p>
              </div>
              <div className="feedback feedback--neutral">
                <strong>{row.is_correct ? "Correcto" : "Incorrecto"}</strong>
                <p>
                  Your answer: {row.user_answer || <em>left blank</em>}
                  {!row.is_correct && row.correct_answers.length > 0 && (
                    <>
                      {" · "}Correct answer: <strong>{row.correct_answers[0]}</strong>
                    </>
                  )}
                </p>
                <p>{row.explanation || row.feedback}</p>
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
