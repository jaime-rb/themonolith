import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Badge,
  EmptyState,
  ErrorPanel,
  Loading,
  PageHeader,
  StatCard,
} from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import type { WritingComparison, WritingSubmission, WritingTask } from "../../types";
import { categoryLabel, criterionLabel, formatDate, percent } from "../../utils/format";

const DRAFT_KEY = "cambridge:writing:draft";

function countWords(text: string): number {
  const matches = text.match(/[A-Za-z][A-Za-z'’-]*/g);
  return matches ? matches.length : 0;
}

function formatTimer(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
    .toString()
    .padStart(2, "0");
  const rest = (seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${rest}`;
}

const TREND_LABELS: Record<string, string> = {
  improving: "Mejorando",
  declining: "Empeorando",
  stable: "Estable",
  insufficient_data: "Datos insuficientes",
};

function bandTone(band: number): "success" | "warning" | "danger" {
  if (band >= 4) return "success";
  if (band >= 3) return "warning";
  return "danger";
}

export function WritingPage() {
  const { level } = useLevel();
  const tasksState = useAsync(() => api.writingTasks({ level }), [level]);
  const submissionsState = useAsync(
    () => api.writingSubmissions({ level, limit: 30 }),
    [level],
  );
  const statsState = useAsync(() => api.writingStats(level), [level]);
  const insightsState = useAsync(() => api.writingInsights(level), [level]);

  const [selectedTask, setSelectedTask] = useState<WritingTask | null>(null);
  const [text, setText] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<WritingSubmission | null>(null);
  const [revisionOf, setRevisionOf] = useState<WritingSubmission | null>(null);
  const [comparison, setComparison] = useState<WritingComparison | null>(null);
  const [viewing, setViewing] = useState<WritingSubmission | null>(null);
  const draftTimer = useRef<number | null>(null);

  const words = countWords(text);

  useEffect(() => {
    if (!running) return;
    const handle = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => window.clearInterval(handle);
  }, [running]);

  useEffect(() => {
    if (!selectedTask) return;
    if (draftTimer.current) window.clearTimeout(draftTimer.current);
    draftTimer.current = window.setTimeout(() => {
      window.localStorage.setItem(
        `${DRAFT_KEY}:${selectedTask.id}`,
        JSON.stringify({ text, elapsed }),
      );
    }, 400);
    return () => {
      if (draftTimer.current) window.clearTimeout(draftTimer.current);
    };
  }, [text, elapsed, selectedTask]);

  const limit = useMemo(() => {
    if (!selectedTask) return null;
    if (words < selectedTask.min_words) return { tone: "warning" as const, text: `${selectedTask.min_words - words} palabras por debajo del mínimo` };
    if (words > selectedTask.max_words)
      return { tone: "danger" as const, text: `${words - selectedTask.max_words} palabras por encima del máximo` };
    return { tone: "success" as const, text: "Dentro del límite de palabras" };
  }, [selectedTask, words]);

  function startTask(task: WritingTask, revision?: WritingSubmission) {
    setSelectedTask(task);
    setResult(null);
    setComparison(null);
    setViewing(null);
    setError(null);
    setRevisionOf(revision ?? null);
    setElapsed(0);
    setRunning(false);

    if (revision) {
      setText(revision.text);
      return;
    }
    const stored = window.localStorage.getItem(`${DRAFT_KEY}:${task.id}`);
    if (stored) {
      try {
        const parsed = JSON.parse(stored) as { text?: string; elapsed?: number };
        setText(parsed.text ?? "");
        setElapsed(parsed.elapsed ?? 0);
        return;
      } catch {
        /* ignore a corrupt draft */
      }
    }
    setText("");
  }

  async function submit() {
    if (!selectedTask) return;
    setBusy(true);
    setError(null);
    try {
      const submission = await api.submitWriting({
        task_id: selectedTask.id,
        text,
        previous_id: revisionOf?.id ?? null,
        time_spent_seconds: elapsed || undefined,
      });
      setResult(submission);
      setRunning(false);
      window.localStorage.removeItem(`${DRAFT_KEY}:${selectedTask.id}`);
      submissionsState.reload();
      statsState.reload();
      insightsState.reload();
      if (submission.previous_id) {
        api
          .writingComparison(submission.id)
          .then(setComparison)
          .catch(() => setComparison(null));
      } else {
        setComparison(null);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo evaluar tu texto");
    } finally {
      setBusy(false);
    }
  }

  async function openSubmission(submission: WritingSubmission) {
    setBusy(true);
    try {
      const full = await api.writingSubmission(submission.id);
      setViewing(full);
      setResult(null);
      setSelectedTask(null);
      setComparison(null);
      if (full.previous_id) {
        api.writingComparison(full.id).then(setComparison).catch(() => undefined);
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo abrir el envío");
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setSelectedTask(null);
    setResult(null);
    setViewing(null);
    setComparison(null);
    setError(null);
    setText("");
    setElapsed(0);
    setRunning(false);
    setRevisionOf(null);
  }

  const tasks = tasksState.data ?? [];
  const submissions = submissionsState.data ?? [];
  const stats = statsState.data;
  const active = result ?? viewing;

  return (
    <div className="stack">
      <PageHeader
        title="Writing"
        subtitle={`Tareas de writing de Cambridge para ${level} con feedback automático e indicativo sobre contenido, logro comunicativo, organización y lengua.`}
        actions={
          active || selectedTask ? (
            <button type="button" className="button button--secondary" onClick={reset}>
              Volver a las tareas
            </button>
          ) : undefined
        }
      />

      {stats && stats.submissions > 0 && (
        <section className="stat-grid" aria-label="Resumen de writing">
          <StatCard label="Envíos" value={stats.submissions} helper={`${stats.revisions} revisiones`} />
          <StatCard
            label="Última banda"
            value={stats.latest_band ? `${stats.latest_band}/5` : "—"}
            helper={stats.first_band ? `primera ${stats.first_band}/5` : undefined}
          />
          <StatCard
            label="Tendencia"
            value={TREND_LABELS[stats.trend] ?? categoryLabel(stats.trend)}
            helper={stats.delta !== undefined ? `${stats.delta >= 0 ? "+" : ""}${stats.delta}` : undefined}
          />
          <StatCard label="Longitud media" value={`${stats.average_words}`} helper="palabras por texto" />
        </section>
      )}

      {error && <ErrorPanel message={error} />}

      {!selectedTask && !active && (
        <>
          <section className="panel">
            <div className="panel__header">
              <div>
                <h2>Elige una tarea</h2>
                <p>Tasks follow the {level} paper structure and word limits.</p>
              </div>
              <Badge tone="neutral">{tasks.length} tasks</Badge>
            </div>
            {tasksState.loading && !tasksState.data ? (
              <Loading label="Cargando las tareas de writing…" />
            ) : tasksState.error ? (
              <ErrorPanel message={tasksState.error} onRetry={tasksState.reload} />
            ) : tasks.length === 0 ? (
              <EmptyState title="No hay tareas de writing para este nivel" />
            ) : (
              <div className="topic-grid">
                {tasks.map((task) => (
                  <article key={task.id} className="topic-card topic-card--static">
                    <div className="topic-card__top">
                      <Badge tone="info">{categoryLabel(task.task_type)}</Badge>
                      <span className="muted">Part {task.part}</span>
                    </div>
                    <h3>{task.title}</h3>
                    <p>{task.instructions}</p>
                    <div className="topic-card__footer">
                      <span className="muted">
                        {task.min_words}–{task.max_words} words · {task.recommended_minutes} min
                      </span>
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => startTask(task)}
                      >
                        Start
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <div className="columns">
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Tus envíos</h2>
                  <p>Cada texto se guarda con su evaluación y su número de versión.</p>
                </div>
              </div>
              {submissionsState.loading && !submissionsState.data ? (
                <Loading label="Cargando los envíos…" />
              ) : submissions.length === 0 ? (
                <EmptyState title="Todavía no has escrito nada">Elige una tarea arriba para empezar.</EmptyState>
              ) : (
                <ul className="attempt-list">
                  {submissions.map((submission) => (
                    <li key={submission.id} className="attempt-item">
                      <div className="attempt-item__body">
                        <div className="attempt-item__head">
                          <strong>{submission.task_title}</strong>
                          <span className="muted">
                            v{submission.version} · {submission.word_count} words ·{" "}
                            {formatDate(submission.created_at)}
                          </span>
                        </div>
                        <p>{submission.text.slice(0, 160)}…</p>
                        <div className="chip-row">
                          <Badge tone={bandTone(submission.evaluation?.overall.band ?? 0)}>
                            Band {submission.evaluation?.overall.band ?? "—"}/5
                          </Badge>
                          <button
                            type="button"
                            className="button button--small button--secondary"
                            onClick={() => void openSubmission(submission)}
                          >
                            Open
                          </button>
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Patrones recurrentes</h2>
                  <p>Rasgos que las comprobaciones automáticas señalan una y otra vez.</p>
                </div>
              </div>
              {insightsState.loading && !insightsState.data ? (
                <Loading label="Cargando los análisis…" />
              ) : !insightsState.data || insightsState.data.evaluated === 0 ? (
                <EmptyState title="Todavía no hay patrones" />
              ) : (
                <>
                  <ul className="bar-list">
                    {insightsState.data.recurring
                      .filter((group) => group.items.length > 0)
                      .map((group) => (
                        <li key={group.category}>
                          <div className="bar-list__head">
                            <span>{categoryLabel(group.category)}</span>
                            <span className="muted">
                              {group.items.map((item) => `${item.value} (${item.count})`).join(", ")}
                            </span>
                          </div>
                        </li>
                      ))}
                  </ul>
                  <p className="muted">{insightsState.data.disclaimer}</p>
                </>
              )}
              {stats && stats.criteria.length > 0 && (
                <>
                  <h3>Banda media por criterio</h3>
                  <ul className="bar-list">
                    {stats.criteria.map((row) => (
                      <li key={row.criterion}>
                        <div className="bar-list__head">
                          <span>{row.criterion}</span>
                          <span className="muted">
                            {row.average_band}/5 · {row.samples} samples
                          </span>
                        </div>
                        <div className="meter">
                          <div className="meter__fill" style={{ width: percent(row.average_band / 5) }} />
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          </div>
        </>
      )}

      {selectedTask && !active && (
        <>
          <section className="panel">
            <div className="exercise-intro__meta">
              <Badge tone="info">{categoryLabel(selectedTask.task_type)}</Badge>
              <span className="muted">
                Part {selectedTask.part} · {selectedTask.min_words}–{selectedTask.max_words} words ·{" "}
                {selectedTask.recommended_minutes} min suggested
              </span>
              {revisionOf && <Badge tone="warning">Revising v{revisionOf.version}</Badge>}
            </div>
            <h2>{selectedTask.title}</h2>
            <p className="instructions">{selectedTask.instructions}</p>
            {selectedTask.criteria.length > 0 && (
              <div className="chip-row">
                {selectedTask.criteria.map((criterion) => (
                  <span key={criterion} className="chip chip--static">
                    {criterion}
                  </span>
                ))}
              </div>
            )}
          </section>

          <section className="panel">
            <label className="field field--grow">
              <span>Tu texto</span>
              <textarea
                className="writing-editor"
                value={text}
                rows={18}
                spellCheck
                placeholder="Escribe aquí tu texto. Usa líneas en blanco para separar párrafos."
                onChange={(event) => setText(event.target.value)}
              />
            </label>
            <div className="writing-toolbar">
              <span className="writing-counter">
                <strong>{words}</strong> words
                {limit && (
                  <>
                    {" · "}
                    <Badge tone={limit.tone}>{limit.text}</Badge>
                  </>
                )}
              </span>
              <span className="timer" aria-label="Tiempo de escritura transcurrido">
                {formatTimer(elapsed)}
              </span>
              <div className="button-row">
                <button
                  type="button"
                  className="button button--small button--secondary"
                  onClick={() => setRunning((value) => !value)}
                >
                  {running ? "Pausar cronómetro" : "Iniciar cronómetro"}
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={() => void submit()}
                  disabled={busy || words < 10}
                  title={words < 10 ? "Escribe al menos 10 palabras" : undefined}
                >
                  {busy ? "Evaluando…" : revisionOf ? "Enviar revisión" : "Enviar para feedback"}
                </button>
              </div>
            </div>
            <p className="muted">
              Drafts are saved in this browser. Feedback is automated and indicative; it is not an
              official Cambridge score.
            </p>
          </section>
        </>
      )}

      {active && active.evaluation && (
        <>
          <section className="panel">
            <div className="panel__header">
              <div>
                <h2>{active.task_title}</h2>
                <p className="muted">
                  v{active.version} · {active.word_count} words · {formatDate(active.created_at)}
                </p>
              </div>
              <Badge tone={bandTone(active.evaluation.overall.band)}>
                Indicative band {active.evaluation.overall.band}/5
              </Badge>
            </div>
            <p>{active.evaluation.overall.summary}</p>
            <p className="muted">{active.evaluation.overall.disclaimer}</p>
            <div className="button-row">
              <button
                type="button"
                className="button button--small"
                onClick={() => {
                  const task = tasks.find((entry) => entry.id === active.task_id);
                  if (task) startTask(task, active);
                }}
              >
                Revisar este texto
              </button>
              <Link to="/statistics" className="button button--small button--secondary">
                Ver estadísticas
              </Link>
            </div>
          </section>

          <div className="writing-criteria">
            {active.evaluation.criteria.map((criterion) => (
              <section key={criterion.criterion} className="panel">
                <div className="panel__header">
                  <div>
                    <h2>{criterionLabel(criterion.criterion)}</h2>
                    <p className="muted">{criterion.label}</p>
                  </div>
                  <Badge tone={bandTone(criterion.band)}>{criterion.band}/5</Badge>
                </div>
                <div className="meter">
                  <div className="meter__fill" style={{ width: percent(criterion.band / 5) }} />
                </div>
                <p>{criterion.comment}</p>
                {criterion.evidence.length > 0 && (
                  <blockquote className="writing-evidence">
                    {criterion.evidence.map((quote, index) => (
                      <span key={`${criterion.criterion}-${index}`}>“{quote}”</span>
                    ))}
                  </blockquote>
                )}
              </section>
            ))}
          </div>

          {active.evaluation.overall.improvements.length > 0 && (
            <section className="panel">
              <h2>Próximas prioridades</h2>
              <ul className="priority-list">
                {active.evaluation.overall.improvements.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>
          )}

          {comparison && comparison.previous && (
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Comparado con la versión anterior</h2>
                  <p>
                    {comparison.word_count
                      ? `${comparison.word_count.previous} → ${comparison.word_count.current} palabras`
                      : ""}
                  </p>
                </div>
                {comparison.overall && (
                  <Badge
                    tone={
                      comparison.overall.current >= comparison.overall.previous ? "success" : "warning"
                    }
                  >
                    {comparison.overall.previous}/5 → {comparison.overall.current}/5
                  </Badge>
                )}
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Criterio</th>
                      <th scope="col">Anterior</th>
                      <th scope="col">Actual</th>
                      <th scope="col">Cambio</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.changes.map((change) => (
                      <tr key={change.criterion}>
                        <td>{change.criterion}</td>
                        <td>{change.previous ?? "—"}</td>
                        <td>{change.current ?? "—"}</td>
                        <td>
                          <Badge
                            tone={
                              change.delta > 0 ? "success" : change.delta < 0 ? "danger" : "neutral"
                            }
                          >
                            {change.delta > 0 ? "+" : ""}
                            {change.delta}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="panel">
            <h2>Texto y estadísticas</h2>
            <div className="writing-text">{active.text}</div>
            <dl className="facts">
              <div>
                <dt>Oraciones</dt>
                <dd>{active.evaluation.statistics.sentences}</dd>
              </div>
              <div>
                <dt>Párrafos</dt>
                <dd>{active.evaluation.statistics.paragraphs}</dd>
              </div>
              <div>
                <dt>Media por oración</dt>
                <dd>{active.evaluation.statistics.average_sentence_words} words</dd>
              </div>
              <div>
                <dt>Diversidad léxica</dt>
                <dd>{active.evaluation.statistics.lexical_diversity}</dd>
              </div>
              <div>
                <dt>Conectores</dt>
                <dd>{active.evaluation.statistics.linkers.join(", ") || "—"}</dd>
              </div>
              <div>
                <dt>Ortografía señalada</dt>
                <dd>{active.evaluation.statistics.suspected_spelling.join(", ") || "—"}</dd>
              </div>
            </dl>
          </section>
        </>
      )}
    </div>
  );
}
