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
import { categoryLabel, percent } from "../../utils/format";

const PRESETS = [
  { label: "7 days", days: 7 },
  { label: "30 days", days: 30 },
  { label: "90 days", days: 90 },
  { label: "365 days", days: 365 },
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
  if (trend.direction === "improving") return { text: "Improving", tone: "success" };
  if (trend.direction === "declining") return { text: "Declining", tone: "danger" };
  if (trend.direction === "stable") return { text: "Stable", tone: "neutral" };
  return { text: "Not enough data", tone: "neutral" };
}

function changeText(change: ChangeInfo): string {
  if (change.absolute === null) return "No comparable period";
  const points = (change.absolute * 100).toFixed(1);
  const sign = change.absolute > 0 ? "+" : "";
  return `${sign}${points} pp vs previous period`;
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

  if (loading) return <Loading label="Calculating your statistics…" />;
  if (overviewState.error && !overview)
    return <ErrorPanel message={overviewState.error} onRetry={overviewState.reload} />;
  if (!overview) return null;

  const types: ExerciseTypeStats[] = typeState.data ?? [];
  const evolution = evolutionState.data;
  const compare = compareState.data;

  return (
    <div className="stack">
      <PageHeader
        title="Statistics"
        subtitle={`General performance and evolution for ${level}, calculated from your recorded answers.`}
        actions={
          <Link to="/progress" className="button button--secondary">
            Topic progress
          </Link>
        }
      />

      <section className="filters" aria-label="Statistics filters">
        <label className="field">
          <span>Period</span>
          <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
            {PRESETS.map((preset) => (
              <option key={preset.days} value={preset.days}>
                Last {preset.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Granularity</span>
          <select value={granularity} onChange={(event) => setGranularity(event.target.value)}>
            <option value="">Automatic</option>
            <option value="day">Day</option>
            <option value="week">Week</option>
            <option value="month">Month</option>
          </select>
        </label>
        <label className="field">
          <span>Exercise type</span>
          <select value={exerciseType} onChange={(event) => setExerciseType(event.target.value)}>
            <option value="">All types</option>
            {EXERCISE_TYPES.map((type) => (
              <option key={type} value={type}>
                {categoryLabel(type)}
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

      <section className="stat-grid" aria-label="General performance">
        <StatCard
          label="Answers"
          value={overview.attempts}
          helper={`${overview.exercises} exercises · ${overview.active_days} active days`}
        />
        <StatCard
          label="Accuracy"
          value={percent(overview.accuracy, 1)}
          helper={compare ? changeText(compare.accuracy_change) : undefined}
        />
        <StatCard
          label="Difficulty-adjusted"
          value={percent(overview.adjusted_accuracy, 1)}
          helper={`Expected ${percent(overview.expected_accuracy, 1)} at this difficulty`}
        />
        <StatCard
          label="Current streak"
          value={`${overview.streak}d`}
          helper={`${overview.correct} correct · ${overview.incorrect} incorrect`}
        />
      </section>

      <section className="stat-grid stat-grid--three">
        <StatCard
          label="Coverage"
          value={percent(overview.coverage)}
          helper={`${overview.topics_practised} of ${overview.topics_available} topics`}
        />
        <StatCard label="Average mastery" value={percent(overview.average_mastery)} helper="Topics with activity" />
        <StatCard
          label="Open errors"
          value={overview.errors_open}
          helper={`${overview.errors_resolved} resolved this period`}
        />
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>By exercise type</h2>
            <p>
              Weighted accuracy, volume and change against the previous period. Sorted from weakest
              to strongest.
            </p>
          </div>
          <Badge tone="neutral">{types.length} types</Badge>
        </div>

        {typeState.loading && !typeState.data ? (
          <Loading label="Loading exercise types…" />
        ) : types.length === 0 ? (
          <EmptyState title="No answers of this type yet">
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
                  <Bar dataKey="accuracy" name="Accuracy" fill="#0f5f5a" radius={[6, 6, 0, 0]} />
                  <Bar
                    dataKey="adjusted_accuracy"
                    name="Difficulty-adjusted"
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
                    <th scope="col">Type</th>
                    <th scope="col">Answers</th>
                    <th scope="col">Accuracy</th>
                    <th scope="col">Adjusted</th>
                    <th scope="col">Last 7 days</th>
                    <th scope="col">Change</th>
                    <th scope="col">Trend</th>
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
            <h2>Evolution</h2>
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
          <Loading label="Loading evolution…" />
        ) : !evolution || evolution.points.length === 0 ? (
          <EmptyState title="No evolution data" />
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
                      name === "Answers"
                        ? String(value ?? 0)
                        : percent(Number(value ?? 0), 1)
                    }
                  />
                  <Legend />
                  <Bar
                    yAxisId="volume"
                    dataKey="attempts"
                    name="Answers"
                    fill="#dfd9c9"
                    radius={[3, 3, 0, 0]}
                  />
                  <Line
                    yAxisId="accuracy"
                    type="monotone"
                    dataKey="accuracy"
                    name="Accuracy"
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
              <h2>By skill</h2>
              <p>All exercise types combined.</p>
            </div>
          </div>
          {skillState.loading && !skillState.data ? (
            <Loading label="Loading skills…" />
          ) : !skillState.data || skillState.data.length === 0 ? (
            <EmptyState title="No skill data" />
          ) : (
            <ul className="bar-list">
              {skillState.data.map((row) => (
                <li key={row.skill}>
                  <div className="bar-list__head">
                    <span>{categoryLabel(row.skill)}</span>
                    <span className="muted">
                      {percent(row.accuracy, 1)} · {row.attempts} answers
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
              <h2>Weakest topics</h2>
              <p>Lowest accuracy in this period.</p>
            </div>
          </div>
          {topicState.loading && !topicState.data ? (
            <Loading label="Loading topics…" />
          ) : !topicState.data || topicState.data.length === 0 ? (
            <EmptyState title="No topic data" />
          ) : (
            <ul className="rank-list">
              {topicState.data.slice(0, 5).map((row) => (
                <li key={row.topic_id}>
                  <div className="rank-list__head">
                    <Link to={`/topics/${row.topic_id}`}>{row.name}</Link>
                    <Badge tone="neutral">{percent(row.accuracy, 1)}</Badge>
                  </div>
                  <span className="muted">
                    {categoryLabel(row.category)} · {row.attempts} answers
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
              <h2>Retention</h2>
              <p>First practice versus later reviews of the same item.</p>
            </div>
          </div>
          {retentionState.data ? (
            <dl className="facts">
              <div>
                <dt>First attempts</dt>
                <dd>
                  {retentionState.data.first_attempts} ·{" "}
                  {percent(retentionState.data.first_accuracy, 1)}
                </dd>
              </div>
              <div>
                <dt>Review attempts</dt>
                <dd>
                  {retentionState.data.review_attempts} ·{" "}
                  {retentionState.data.review_attempts > 0
                    ? percent(retentionState.data.review_accuracy, 1)
                    : "—"}
                </dd>
              </div>
              <div>
                <dt>Reviews due</dt>
                <dd>{retentionState.data.reviews_due}</dd>
              </div>
              <div>
                <dt>Total lapses</dt>
                <dd>{retentionState.data.total_lapses}</dd>
              </div>
            </dl>
          ) : (
            <EmptyState title="No retention data" />
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Errors</h2>
              <p>Classified mistakes in this period.</p>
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
