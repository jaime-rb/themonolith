import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorPanel, Loading, MasteryBar, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import {
  categoryLabel,
  formatDay,
  masteryTone,
  percent,
  reasonLabel,
  reasonTone,
} from "../../utils/format";

export function ProgressPage() {
  const { level } = useLevel();
  const progressState = useAsync(() => api.progressTopics(level), [level]);
  const dashboardState = useAsync(() => api.dashboard(level), [level]);

  return (
    <div className="stack">
      <PageHeader
        title="Progreso"
        subtitle={`Estimaciones de dominio y calendario de repaso para ${level}. El dominio combina acierto, dificultad y confianza.`}
        actions={
          <Link to="/history" className="button button--secondary">
            Historial de intentos
          </Link>
        }
      />

      {progressState.loading && !progressState.data ? (
        <Loading label="Cargando el progreso…" />
      ) : progressState.error ? (
        <ErrorPanel message={progressState.error} onRetry={progressState.reload} />
      ) : !progressState.data || progressState.data.length === 0 ? (
        <EmptyState
          title="Todavía no hay progreso por tema"
          action={
            <Link to="/practice" className="button">
              Practise a topic
            </Link>
          }
        >
          Mastery is derived from your attempts, so it starts empty.
        </EmptyState>
      ) : (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Dominio por tema</h2>
              <p>Primero los más bajos. Las fechas de repaso vienen de la repetición espaciada.</p>
            </div>
            <Badge tone="neutral">{progressState.data.length} topics</Badge>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Tema</th>
                  <th scope="col">Categoría</th>
                  <th scope="col">Dominio</th>
                  <th scope="col">Acierto</th>
                  <th scope="col">Intentos</th>
                  <th scope="col">Próximo repaso</th>
                  <th scope="col" />
                </tr>
              </thead>
              <tbody>
                {progressState.data.map((row) => (
                  <tr key={row.topic_id}>
                    <td>
                      <Link to={`/topics/${row.topic_id}`}>{row.name}</Link>
                    </td>
                    <td>{categoryLabel(row.category)}</td>
                    <td>
                      <div className="table-mastery">
                        <MasteryBar value={row.mastery} showValue={false} />
                        <Badge tone={masteryTone(row.mastery)}>{percent(row.mastery)}</Badge>
                      </div>
                    </td>
                    <td>{percent(row.accuracy)}</td>
                    <td>{row.attempts}</td>
                    <td>{formatDay(row.next_review_at)}</td>
                    <td>
                      <Link to={`/practice/${row.topic_id}`} className="text-link">
                        Practise
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {dashboardState.data && dashboardState.data.recommendations.length > 0 && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Próximas recomendaciones</h2>
              <p>Sugerencias adaptativas que combinan puntos flojos y repasos pendientes.</p>
            </div>
          </div>
          <ul className="recommendation-list">
            {dashboardState.data.recommendations.map((item) => (
              <li key={item.topic_id} className="recommendation">
                <div className="recommendation__main">
                  <div className="recommendation__title">
                    <strong>{item.name}</strong>
                    <Badge tone={reasonTone(item.reason)}>{reasonLabel(item.reason)}</Badge>
                  </div>
                  <span className="muted">
                    {categoryLabel(item.category)} · {item.attempts} attempts · mastery{" "}
                    {percent(item.mastery)}
                  </span>
                </div>
                <Link to={`/practice/${item.topic_id}`} className="button button--small">
                  Practise
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
