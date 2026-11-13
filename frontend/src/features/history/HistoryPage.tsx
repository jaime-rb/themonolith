import { useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { categoryLabel, formatDate, percent, titleCase } from "../../utils/format";

type Filter = "all" | "correct" | "incorrect";

export function HistoryPage() {
  const { level } = useLevel();
  const [filter, setFilter] = useState<Filter>("all");
  const state = useAsync(() => api.attempts({ level, limit: 200 }), [level]);

  const attempts = (state.data ?? []).filter((attempt) => {
    if (filter === "correct") return attempt.is_correct;
    if (filter === "incorrect") return !attempt.is_correct;
    return true;
  });
  const total = state.data?.length ?? 0;
  const correct = state.data?.filter((attempt) => attempt.is_correct).length ?? 0;

  return (
    <div className="stack">
      <PageHeader
        title="Historial de intentos"
        subtitle={`Cada respuesta se guarda como un registro inmutable en el nivel ${level}.`}
        actions={
          <Link to="/progress" className="button button--secondary">
            Progreso por tema
          </Link>
        }
      />

      <section className="stat-grid stat-grid--three">
        <div className="stat-card">
          <span className="stat-card__label">Intentos</span>
          <strong className="stat-card__value">{total}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-card__label">Correctas</span>
          <strong className="stat-card__value">{correct}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-card__label">Acierto</span>
          <strong className="stat-card__value">{percent(total ? correct / total : 0)}</strong>
        </div>
      </section>

      <div className="filters filters--compact">
        <label className="field">
          <span>Mostrar</span>
          <select value={filter} onChange={(event) => setFilter(event.target.value as Filter)}>
            <option value="all">Todas las respuestas</option>
            <option value="correct">Solo correctas</option>
            <option value="incorrect">Solo incorrectas</option>
          </select>
        </label>
      </div>

      {state.loading && !state.data ? (
        <Loading label="Cargando el historial…" />
      ) : state.error ? (
        <ErrorPanel message={state.error} onRetry={state.reload} />
      ) : attempts.length === 0 ? (
        <EmptyState
          title="Todavía no hay intentos"
          action={
            <Link to="/practice" className="button">
              Start practising
            </Link>
          }
        >
          Complete an exercise and every answer will appear here.
        </EmptyState>
      ) : (
        <ul className="attempt-list">
          {attempts.map((attempt) => (
            <li key={attempt.id} className="attempt-item">
              <span
                className={`activity-list__status activity-list__status--${
                  attempt.is_correct ? "correct" : "incorrect"
                }`}
                aria-label={attempt.is_correct ? "Correcta" : "Incorrecta"}
              >
                {attempt.is_correct ? "✓" : "×"}
              </span>
              <div className="attempt-item__body">
                <div className="attempt-item__head">
                  <strong>{attempt.exercise_title}</strong>
                  <span className="muted">
                    {attempt.level} · {categoryLabel(attempt.skill)} · {formatDate(attempt.created_at)}
                  </span>
                </div>
                <p>{attempt.item_prompt}</p>
                <div className="attempt-item__answers">
                  <span>
                    Your answer: <strong>{attempt.answer || "(blank)"}</strong>
                  </span>
                  {!attempt.is_correct && <span className="muted">{attempt.feedback}</span>}
                </div>
                {attempt.topics.length > 0 && (
                  <div className="chip-row">
                    {attempt.topics.map((topicId) => (
                      <Link key={topicId} to={`/topics/${topicId}`} className="chip">
                        {titleCase(topicId)}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
