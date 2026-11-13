import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { categoryLabel, formatDate } from "../../utils/format";

type ResolvedFilter = "open" | "all" | "resolved";

export function ErrorBankPage() {
  const { level } = useLevel();
  const [category, setCategory] = useState("");
  const [resolvedFilter, setResolvedFilter] = useState<ResolvedFilter>("open");
  const categoriesState = useAsync(() => api.categories(), []);
  const errorsState = useAsync(
    () =>
      api.errors({
        level,
        category: category || undefined,
        resolved: resolvedFilter === "all" ? undefined : resolvedFilter === "resolved",
      }),
    [level, category, resolvedFilter],
  );

  async function resolve(errorId: number) {
    try {
      await api.resolveError(errorId);
      errorsState.reload();
    } catch {
      errorsState.reload();
    }
  }

  return (
    <div className="stack">
      <PageHeader
        title="Banco de errores"
        subtitle={`Errores clasificados de tus intentos en ${level}, con explicaciones y enlaces para reintentar.`}
        actions={
          <Link to="/practice" className="button">
            Práctica nueva
          </Link>
        }
      />

      <div className="filters filters--compact">
        <label className="field">
          <span>Categoría</span>
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">Todas las categorías</option>
            {(categoriesState.data?.categories ?? []).map((entry) => (
              <option key={entry} value={entry}>
                {categoryLabel(entry)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Estado</span>
          <select
            value={resolvedFilter}
            onChange={(event) => setResolvedFilter(event.target.value as ResolvedFilter)}
          >
            <option value="open">Abiertos</option>
            <option value="all">All</option>
            <option value="resolved">Resueltos</option>
          </select>
        </label>
      </div>

      {errorsState.loading && !errorsState.data ? (
        <Loading label="Cargando los errores…" />
      ) : errorsState.error ? (
        <ErrorPanel message={errorsState.error} onRetry={errorsState.reload} />
      ) : !errorsState.data || errorsState.data.length === 0 ? (
        <EmptyState title="No hay errores en esta vista">
          Either your answers are all correct, or the filters hide the remaining errors.
        </EmptyState>
      ) : (
        <ul className="error-list">
          {errorsState.data.map((record) => (
            <li key={record.id} className={`error-card ${record.resolved ? "is-resolved" : ""}`}>
              <div className="error-card__head">
                <div className="chip-row">
                  <Badge tone="danger">{categoryLabel(record.category)}</Badge>
                  {record.topic_name && <Badge tone="info">{record.topic_name}</Badge>}
                  {record.resolved && <Badge tone="success">Resuelto</Badge>}
                </div>
                <span className="muted">{formatDate(record.created_at)}</span>
              </div>

              <p className="error-card__prompt">{record.item_prompt}</p>
              <div className="answer-comparison">
                <div>
                  <span className="answer-comparison__label">Tu respuesta</span>
                  <strong className="is-wrong">{record.user_answer || "(blank)"}</strong>
                </div>
                <div>
                  <span className="answer-comparison__label">Respuesta correcta</span>
                  <strong className="is-right">{record.correct_answer || "—"}</strong>
                </div>
              </div>
              {record.explanation && <p className="error-card__explanation">{record.explanation}</p>}

              <div className="button-row">
                {record.topic_id && (
                  <Link to={`/practice/${record.topic_id}`} className="button button--small">
                    Retry this topic
                  </Link>
                )}
                {!record.resolved && (
                  <button
                    type="button"
                    className="button button--small button--secondary"
                    onClick={() => void resolve(record.id)}
                  >
                    Mark as resolved
                  </button>
                )}
                <span className="muted">{record.exercise_title}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
