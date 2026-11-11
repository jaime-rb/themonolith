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
        title="Attempt history"
        subtitle={`Every answer is stored as an immutable record at level ${level}.`}
        actions={
          <Link to="/progress" className="button button--secondary">
            Topic progress
          </Link>
        }
      />

      <section className="stat-grid stat-grid--three">
        <div className="stat-card">
          <span className="stat-card__label">Attempts</span>
          <strong className="stat-card__value">{total}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-card__label">Correct</span>
          <strong className="stat-card__value">{correct}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-card__label">Accuracy</span>
          <strong className="stat-card__value">{percent(total ? correct / total : 0)}</strong>
        </div>
      </section>

      <div className="filters filters--compact">
        <label className="field">
          <span>Show</span>
          <select value={filter} onChange={(event) => setFilter(event.target.value as Filter)}>
            <option value="all">All answers</option>
            <option value="correct">Correct only</option>
            <option value="incorrect">Incorrect only</option>
          </select>
        </label>
      </div>

      {state.loading && !state.data ? (
        <Loading label="Loading history…" />
      ) : state.error ? (
        <ErrorPanel message={state.error} onRetry={state.reload} />
      ) : attempts.length === 0 ? (
        <EmptyState
          title="No attempts yet"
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
                aria-label={attempt.is_correct ? "Correct" : "Incorrect"}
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
