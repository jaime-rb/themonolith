import { Link } from "react-router-dom";
import { useLevel } from "../../context/LevelContext";
import { useProfile } from "../../context/ProfileContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import {
  categoryLabel,
  examGoalLabel,
  exerciseLabel,
  formatDate,
  masteryTone,
  percent,
  reasonLabel,
  reasonTone,
} from "../../utils/format";
import {
  Badge,
  EmptyState,
  ErrorPanel,
  Loading,
  MasteryBar,
  PageHeader,
  StatCard,
} from "../../components/ui";

export function DashboardPage() {
  const { level, levels } = useLevel();
  const { profile } = useProfile();
  const { data, loading, error, reload } = useAsync(() => api.dashboard(level), [level]);

  const examName = levels.find((entry) => entry.code === level)?.exam_name ?? level;
  // The stored goal is a snake_case id (`C1_ADVANCED`); it is a proper name, so
  // it keeps its capitals instead of being lowercased into running text.
  const goal = profile?.target_exam ? examGoalLabel(profile.target_exam) : null;

  if (loading && !data) return <Loading label="Cargando tu panel…" />;
  if (error && !data) return <ErrorPanel message={error} onRetry={reload} />;
  if (!data) return null;

  const hasActivity = data.totals.attempts > 0;

  return (
    <div className="stack">
      <PageHeader
        title="Tu panel de entrenamiento"
        subtitle={`Nivel de práctica ${level} (${examName})${
          goal ? ` · preparando ${goal}` : " · sin examen objetivo"
        }`}
        actions={
          <Link to="/session" className="button">
            Empezar sesión adaptativa
          </Link>
        }
      />

      <section className="stat-grid" aria-label="Resumen de rendimiento">
        <StatCard label="Preguntas respondidas" value={data.totals.attempts} helper={`${data.totals.exercises_practised} ejercicios`} />
        <StatCard label="Acierto global" value={percent(data.totals.accuracy)} helper={`${data.totals.correct} correctas`} />
        <StatCard label="Sesiones de estudio" value={data.totals.study_sessions} helper="Todos los niveles" />
        <StatCard label="Repasos pendientes" value={data.due_review_count} helper={`En nivel ${level}`} />
      </section>

      {!hasActivity && (
        <section className="panel panel--accent">
          <h2>Establezcamos una base</h2>
          <p>
            Elige un tema y completa un ejercicio. Cada respuesta actualiza tu estimación de
            dominio, tu banco de errores y la próxima fecha de repaso.
          </p>
          <div className="button-row">
            <Link to="/session" className="button">
              Empezar una sesión adaptativa
            </Link>
            <Link to="/practice" className="button button--secondary">
              Elegir un solo tema
            </Link>
          </div>
        </section>
      )}

      <div className="columns">
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Siguiente recomendado</h2>
              <p>Elegido a partir de tu dominio, tus errores y tu calendario de repaso.</p>
            </div>
          </div>
          {data.recommendations.length === 0 ? (
            <EmptyState title="Todavía no hay recomendaciones">
              Completa un ejercicio para desbloquear las sugerencias adaptativas.
            </EmptyState>
          ) : (
            <ul className="recommendation-list">
              {data.recommendations.map((item) => (
                <li key={item.topic_id} className="recommendation">
                  <div className="recommendation__main">
                    <div className="recommendation__title">
                      <strong>{item.name}</strong>
                      <Badge tone={reasonTone(item.reason)}>{reasonLabel(item.reason)}</Badge>
                    </div>
                    <span className="muted">
                      {categoryLabel(item.category)} · {item.attempts}{" "}
                      {item.attempts === 1 ? "intento" : "intentos"}
                    </span>
                    <MasteryBar value={item.mastery} />
                  </div>
                  <Link to={`/practice/${item.topic_id}`} className="button button--small">
                    Practicar
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Weakest topics</h2>
              <p>Lowest estimated mastery at {level}.</p>
            </div>
            <Link to="/progress" className="text-link">
              Progreso completo
            </Link>
          </div>
          {data.weakest_topics.length === 0 ? (
            <EmptyState title="Todavía no hay datos de temas">
              Tus temas más flojos aparecerán tras tus primeras respuestas.
            </EmptyState>
          ) : (
            <ul className="rank-list">
              {data.weakest_topics.map((topic) => (
                <li key={topic.topic_id}>
                  <div className="rank-list__head">
                    <Link to={`/topics/${topic.topic_id}`}>{topic.name}</Link>
                    <Badge tone={masteryTone(topic.mastery)}>
                      {percent(topic.mastery)} de dominio
                    </Badge>
                  </div>
                  <MasteryBar value={topic.mastery} showValue={false} />
                  <span className="muted">
                    {topic.attempts} intentos · {percent(topic.accuracy)} de acierto
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {data.due_reviews.length > 0 && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Pendientes de repaso</h2>
              <p>La repetición espaciada devuelve estos temas en el momento adecuado.</p>
            </div>
          </div>
          <div className="chip-row">
            {data.due_reviews.map((review) => (
              <Link key={review.topic_id} to={`/practice/${review.topic_id}`} className="chip">
                {review.name}
                <span className="muted"> · {formatDate(review.due_at)}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <div className="columns">
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Acierto por destreza</h2>
              <p>Todos los niveles combinados.</p>
            </div>
          </div>
          {data.by_skill.length === 0 ? (
            <EmptyState title="Todavía no hay datos por destreza" />
          ) : (
            <ul className="bar-list">
              {data.by_skill.map((skill) => (
                <li key={skill.skill}>
                  <div className="bar-list__head">
                    <span>{categoryLabel(skill.skill)}</span>
                    <span className="muted">
                      {percent(skill.accuracy)} · {skill.attempts} respuestas
                    </span>
                  </div>
                  <div className="meter">
                    <div className="meter__fill" style={{ width: percent(skill.accuracy) }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Actividad reciente</h2>
              <p>Tus últimas correcciones.</p>
            </div>
            <Link to="/history" className="text-link">
              Historial
            </Link>
          </div>
          {data.recent_activities.length === 0 ? (
            <EmptyState title="Aquí aún no hay nada">
              Responde algunas preguntas para ver tu actividad.
            </EmptyState>
          ) : (
            <ul className="activity-list">
              {data.recent_activities.map((activity) => (
                <li key={activity.exercise_id}>
                  {/* The share that was right, not a tick or a cross: an
                      exercise is several items, so one symbol said nothing
                      about how it actually went. */}
                  <span
                    className={`activity-list__score activity-list__score--${
                      activity.accuracy === 1 ? "correct" : "mixed"
                    }`}
                    aria-label={`${percent(activity.accuracy)} de acierto`}
                  >
                    {percent(activity.accuracy)}
                  </span>
                  <div>
                    <strong>{activity.exercise_title}</strong>
                    <p className="muted">
                      {exerciseLabel(activity.exercise_type)} · {activity.level}
                    </p>
                    <span className="muted">
                      {activity.correct} de {activity.total} correctas ·{" "}
                      {formatDate(activity.created_at)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
