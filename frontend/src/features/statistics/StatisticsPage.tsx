import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge, EmptyState, ErrorPanel, Loading, MasteryBar, PageHeader, StatCard } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import type { ChangeInfo, ExerciseTypeStats, TrendInfo } from "../../types";
import { categoryLabel, exerciseLabel, percent } from "../../utils/format";

const PRESETS = [
  { label: "7 días", days: 7 },
  { label: "30 días", days: 30 },
  { label: "90 días", days: 90 },
  { label: "365 días", days: 365 },
];

const EXERCISE_TYPES = [
  "MULTIPLE_CHOICE",
  "OPEN_CLOZE",
  "WORD_FORMATION",
  "KEY_WORD_TRANSFORMATION",
  "GAPPED_TEXT",
  "MATCHING",
];

function isoDay(offsetDays = 0): string {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

function trendLabel(trend: TrendInfo): { text: string; tone: "success" | "danger" | "neutral" } {
  if (trend.direction === "improving") return { text: "Mejorando", tone: "success" };
  if (trend.direction === "declining") return { text: "Empeorando", tone: "danger" };
  if (trend.direction === "stable") return { text: "Estable", tone: "neutral" };
  return { text: "Datos insuficientes", tone: "neutral" };
}

function changeText(change: ChangeInfo): string {
  if (change.absolute === null) return "Sin periodo comparable";
  const points = (change.absolute * 100).toFixed(1);
  const sign = change.absolute > 0 ? "+" : "";
  return `${sign}${points} pp frente al periodo anterior`;
}

function changeTone(change: ChangeInfo): "success" | "danger" | "neutral" {
  if (change.absolute === null) return "neutral";
  if (change.absolute > 0.005) return "success";
  if (change.absolute < -0.005) return "danger";
  return "neutral";
}

export function StatisticsPage() {
  const { level } = useLevel();
  const [days, setDays] = useState(30);
  const [granularity, setGranularity] = useState("");
  const [exerciseType, setExerciseType] = useState("");

  const params = useMemo(() => {
    const query: Record<string, string | number> = {
      level,
      from: isoDay(-(days - 1)),
      to: isoDay(0),
    };
    if (granularity) query.granularity = granularity;
    if (exerciseType) query.exercise_type = exerciseType;
    return query;
  }, [level, days, granularity, exerciseType]);

  const overviewState = useAsync(() => api.statsOverview(params), [params]);
  const typeState = useAsync(() => api.statsByExerciseType(params), [params]);
  const evolutionState = useAsync(() => api.statsEvolution(params), [params]);
  const skillState = useAsync(() => api.statsBySkill(params), [params]);
  const topicState = useAsync(() => api.statsByTopic(params), [params]);
  const compareState = useAsync(() => api.statsCompare(params), [params]);
  const retentionState = useAsync(() => api.statsRetention(params), [params]);
  const errorState = useAsync(() => api.statsErrors(params), [params]);

  const overview = overviewState.data;
  const loading = overviewState.loading && !overview;

  if (loading) return <Loading label="Calculando tus estadísticas…" />;
  if (overviewState.error && !overview)
    return <ErrorPanel message={overviewState.error} onRetry={overviewState.reload} />;
  if (!overview) return null;

  const types: ExerciseTypeStats[] = typeState.data ?? [];
  const evolution = evolutionState.data;
  const compare = compareState.data;

  return (
    <div className="stack">
      <PageHeader
        title="Estadísticas"
        subtitle={`Rendimiento general y evolución para ${level}, calculado a partir de tus respuestas registradas.`}
        actions={
          <Link to="/progress" className="button button--secondary">
            Progreso por tema
          </Link>
        }
      />

      <section className="filters" aria-label="Filtros de estadísticas">
        <label className="field">
          <span>Periodo</span>
          <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
            {PRESETS.map((preset) => (
              <option key={preset.days} value={preset.days}>
                Últimos {preset.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Granularidad</span>
          <select value={granularity} onChange={(event) => setGranularity(event.target.value)}>
            <option value="">Automática</option>
            <option value="day">Día</option>
            <option value="week">Semana</option>
            <option value="month">Mes</option>
          </select>
        </label>
        <label className="field">
          <span>Tipo de ejercicio</span>
          <select value={exerciseType} onChange={(event) => setExerciseType(event.target.value)}>
            <option value="">Todos los tipos</option>
            {EXERCISE_TYPES.map((type) => (
              <option key={type} value={type}>
                {exerciseLabel(type)}
              </option>
            ))}
          </select>
        </label>
        <span className="muted statistics-period">
          {overview.period.from} → {overview.period.to} · {overview.period.granularity}
        </span>
      </section>

      {overview.confidence === "low" && overview.attempts > 0 && (
        <p className="notice notice--warning">
          Only {overview.attempts} answers in this period. Comparisons and trends need at least 10
          answers to be meaningful.
        </p>
      )}

      <section className="stat-grid" aria-label="Rendimiento general">
        <StatCard
          label="Respuestas"
          value={overview.attempts}
          helper={`${overview.exercises} exercises · ${overview.active_days} active days`}
        />
        <StatCard
          label="Acierto"
          value={percent(overview.accuracy, 1)}
          helper={compare ? changeText(compare.accuracy_change) : undefined}
        />
        <StatCard
          label="Ajustado por dificultad"
          value={percent(overview.adjusted_accuracy, 1)}
          helper={`Expected ${percent(overview.expected_accuracy, 1)} at this difficulty`}
        />
        <StatCard
          label="Racha actual"
          value={`${overview.streak}d`}
          helper={`${overview.correct} correct · ${overview.incorrect} incorrect`}
        />
      </section>

      <section className="stat-grid stat-grid--three">
        <StatCard
          label="Cobertura"
          value={percent(overview.coverage)}
          helper={`${overview.topics_practised} of ${overview.topics_available} topics`}
        />
        <StatCard label="Dominio medio" value={percent(overview.average_mastery)} helper="Temas con actividad" />
        <StatCard
          label="Errores abiertos"
          value={overview.errors_open}
          helper={`${overview.errors_resolved} resolved this period`}
        />
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Por tipo de ejercicio</h2>
            <p>
              Weighted accuracy, volume and change against the previous period. Sorted from weakest
              to strongest.
            </p>
          </div>
          <Badge tone="neutral">{types.length} types</Badge>
        </div>

        {typeState.loading && !typeState.data ? (
          <Loading label="Cargando los tipos de ejercicio…" />
        ) : types.length === 0 ? (
          <EmptyState title="Todavía no hay respuestas de este tipo">
            Try a different period, level or exercise type.
          </EmptyState>
        ) : (
          <>
            <div className="chart chart--tall">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={types} margin={{ top: 8, right: 8, bottom: 8, left: -18 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2ded2" vertical={false} />
                  <XAxis
                    dataKey="exercise_type"
                    tickFormatter={(value: string) => categoryLabel(value)}
                    tick={{ fontSize: 11 }}
                    interval={0}
                    angle={-12}
                    textAnchor="end"
                    height={54}
                  />
                  <YAxis tickFormatter={(value: number) => `${Math.round(value * 100)}%`} domain={[0, 1]} tick={{ fontSize: 11 }} />
                  <Tooltip
                    formatter={(value: number) => percent(value, 1)}
                    labelFormatter={(value: string) => categoryLabel(value)}
                  />
                  <Bar dataKey="accuracy" name="Acierto" fill="#0f5f5a" radius={[6, 6, 0, 0]} />
                  <Bar
                    dataKey="adjusted_accuracy"
                    name="Ajustado"
                    fill="#b98a2f"
                    radius={[6, 6, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Tipo</th>
                    <th scope="col">Respuestas</th>
                    <th scope="col">Acierto</th>
                    <th scope="col">Ajustado</th>
                    <th scope="col">Últimos 7 días</th>
                    <th scope="col">Cambio</th>
                    <th scope="col">Tendencia</th>
                  </tr>
                </thead>
                <tbody>
                  {types.map((row) => {
                    const trend = trendLabel(row.trend);
                    return (
                      <tr key={row.exercise_type}>
                        <td>
                          <Link to={`/statistics?type=${row.exercise_type}`}>
                            {categoryLabel(row.exercise_type)}
                          </Link>
                        </td>
                        <td>
                          {row.attempts}
                          <span className="muted"> · {row.exercises} ex.</span>
                        </td>
                        <td>
                          <div className="table-mastery">
                            <MasteryBar value={row.accuracy} showValue={false} />
                            <span>{percent(row.accuracy, 1)}</span>
                          </div>
                        </td>
                        <td>{percent(row.adjusted_accuracy, 1)}</td>
                        <td>
                          {row.accuracy_last_7d === null
                            ? "—"
                            : `${percent(row.accuracy_last_7d, 1)} (${row.attempts_last_7d})`}
                        </td>
                        <td>
                          <Badge tone={changeTone(row.change)}>{changeText(row.change)}</Badge>
                        </td>
                        <td>
                          <Badge tone={trend.tone}>{trend.text}</Badge>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Evolución</h2>
            <p>
              Accuracy with a 7-point moving average and answer volume. Empty periods show as zero;
              nothing is interpolated.
            </p>
          </div>
          {retentionState.data && (
            <Badge tone="neutral">
              First {percent(retentionState.data.first_accuracy, 1)} · Review{" "}
              {retentionState.data.review_attempts > 0
                ? percent(retentionState.data.review_accuracy, 1)
                : "—"}
            </Badge>
          )}
        </div>

        {evolutionState.loading && !evolution ? (
          <Loading label="Cargando la evolución…" />
        ) : !evolution || evolution.points.length === 0 ? (
          <EmptyState title="Sin datos de evolución" />
        ) : (
          <>
            <div className="chart">
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={evolution.points} margin={{ top: 8, right: 12, bottom: 8, left: -18 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2ded2" />
                  <XAxis dataKey="bucket" tick={{ fontSize: 10 }} minTickGap={18} />
                  <YAxis
                    yAxisId="accuracy"
                    domain={[0, 1]}
                    tickFormatter={(value: number) => `${Math.round(value * 100)}%`}
                    tick={{ fontSize: 11 }}
                  />
                  <YAxis yAxisId="volume" orientation="right" tick={{ fontSize: 11 }} />
                  <Tooltip
                    formatter={(value, name) =>
                      name === "Respuestas"
                        ? String(value ?? 0)
                        : percent(Number(value ?? 0), 1)
                    }
                  />
                  <Legend />
                  <Bar
                    yAxisId="volume"
                    dataKey="attempts"
                    name="Respuestas"
                    fill="#dfd9c9"
                    radius={[3, 3, 0, 0]}
                  />
                  <Line
                    yAxisId="accuracy"
                    type="monotone"
                    dataKey="accuracy"
                    name="Acierto"
                    stroke="#0f5f5a"
                    strokeWidth={1.5}
                    dot={false}
                  />
                  <Line
                    yAxisId="accuracy"
                    type="monotone"
                    dataKey="moving_average"
                    name="7-point average"
                    stroke="#b98a2f"
                    strokeWidth={2.5}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </>
        )}
      </section>

      <div className="columns">
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Por destreza</h2>
              <p>Todos los tipos de ejercicio combinados.</p>
            </div>
          </div>
          {skillState.loading && !skillState.data ? (
            <Loading label="Cargando las destrezas…" />
          ) : !skillState.data || skillState.data.length === 0 ? (
            <EmptyState title="Sin datos por destreza" />
          ) : (
            <ul className="bar-list">
              {skillState.data.map((row) => (
                <li key={row.skill}>
                  <div className="bar-list__head">
                    <span>{categoryLabel(row.skill)}</span>
                    <span className="muted">
                      {percent(row.accuracy, 1)} · {row.attempts} respuestas
                    </span>
                  </div>
                  <div className="meter">
                    <div className="meter__fill" style={{ width: percent(row.accuracy) }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Temas más flojos</h2>
              <p>Menor acierto en este periodo.</p>
            </div>
          </div>
          {topicState.loading && !topicState.data ? (
            <Loading label="Cargando los temas…" />
          ) : !topicState.data || topicState.data.length === 0 ? (
            <EmptyState title="Sin datos de temas" />
          ) : (
            <ul className="rank-list">
              {topicState.data.slice(0, 5).map((row) => (
                <li key={row.topic_id}>
                  <div className="rank-list__head">
                    <Link to={`/topics/${row.topic_id}`}>{row.name}</Link>
                    <Badge tone="neutral">{percent(row.accuracy, 1)}</Badge>
                  </div>
                  <span className="muted">
                    {categoryLabel(row.category)} · {row.attempts} respuestas
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <div className="columns">
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Retención</h2>
              <p>Primera práctica frente a repasos posteriores del mismo ítem.</p>
            </div>
          </div>
          {retentionState.data ? (
            <dl className="facts">
              <div>
                <dt>Primeros intentos</dt>
                <dd>
                  {retentionState.data.first_attempts} ·{" "}
                  {percent(retentionState.data.first_accuracy, 1)}
                </dd>
              </div>
              <div>
                <dt>Intentos de repaso</dt>
                <dd>
                  {retentionState.data.review_attempts} ·{" "}
                  {retentionState.data.review_attempts > 0
                    ? percent(retentionState.data.review_accuracy, 1)
                    : "—"}
                </dd>
              </div>
              <div>
                <dt>Repasos pendientes</dt>
                <dd>{retentionState.data.reviews_due}</dd>
              </div>
              <div>
                <dt>Fallos totales</dt>
                <dd>{retentionState.data.total_lapses}</dd>
              </div>
            </dl>
          ) : (
            <EmptyState title="Sin datos de retención" />
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Errores</h2>
              <p>Errores clasificados en este periodo.</p>
            </div>
            <Link to="/errors" className="text-link">
              Error bank
            </Link>
          </div>
          {errorState.data ? (
            errorState.data.total === 0 ? (
              <EmptyState title="No errors in this period" />
            ) : (
              <>
                <div className="chip-row">
                  <Badge tone="danger">{errorState.data.open} open</Badge>
                  <Badge tone="success">{errorState.data.resolved} resolved</Badge>
                  <Badge tone="neutral">
                    {percent(errorState.data.resolution_rate)} resolved
                  </Badge>
                </div>
                <ul className="bar-list">
                  {errorState.data.by_category.slice(0, 5).map((row) => (
                    <li key={row.category}>
                      <div className="bar-list__head">
                        <span>{categoryLabel(row.category)}</span>
                        <span className="muted">{row.total} errors</span>
                      </div>
                      <div className="meter">
                        <div
                          className="meter__fill"
                          style={{ width: percent(row.total / Math.max(1, errorState.data!.total)) }}
                        />
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )
          ) : (
            <EmptyState title="No error data" />
          )}
        </section>
      </div>

      {compare && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Compared with the previous period</h2>
              <p>
                {compare.previous_period.from} → {compare.previous_period.to} versus{" "}
                {compare.period.from} → {compare.period.to}.
              </p>
            </div>
          </div>
          <dl className="facts">
            <div>
              <dt>Answers</dt>
              <dd>
                {compare.current.attempts}
                <span className="muted">
                  {" "}
                  ({compare.volume_change >= 0 ? "+" : ""}
                  {compare.volume_change})
                </span>
              </dd>
            </div>
            <div>
              <dt>Accuracy</dt>
              <dd>
                {percent(compare.current.accuracy, 1)}
                <span className="muted"> ({percent(compare.previous.accuracy, 1)} before)</span>
              </dd>
            </div>
            <div>
              <dt>Change</dt>
              <dd>
                <Badge tone={changeTone(compare.accuracy_change)}>
                  {changeText(compare.accuracy_change)}
                </Badge>
              </dd>
            </div>
            <div>
              <dt>Open errors</dt>
              <dd>
                {compare.current.errors_open}
                <span className="muted"> ({compare.previous.errors_open} before)</span>
              </dd>
            </div>
          </dl>
        </section>
      )}
    </div>
  );
}
