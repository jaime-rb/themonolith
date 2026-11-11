import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { TopicCard } from "../../components/TopicCard";
import { EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { categoryLabel } from "../../utils/format";

export function TopicsPage({ variant = "practice" }: { variant?: "practice" | "catalog" }) {
  const { level } = useLevel();
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");

  useEffect(() => {
    const handle = window.setTimeout(() => setSearch(query.trim()), 300);
    return () => window.clearTimeout(handle);
  }, [query]);

  const categoriesState = useAsync(() => api.categories(), []);
  const coverageState = useAsync(() => api.coverage(level), [level]);
  const topicsState = useAsync(
    () =>
      api.topics({
        level,
        category: category || undefined,
        q: search || undefined,
      }),
    [level, category, search],
  );

  const isCatalog = variant === "catalog";
  const title = isCatalog ? "Grammar & Vocabulary" : "Practice";
  const subtitle = isCatalog
    ? `Browse the ${level} catalogue by category, topic and subtopic.`
    : `Choose a ${level} topic to generate a validated exercise.`;

  const coverage = coverageState.data;

  return (
    <div className="stack">
      <PageHeader
        title={title}
        subtitle={subtitle}
        actions={
          <Link to="/progress" className="button button--secondary">
            View progress
          </Link>
        }
      />

      <section className="filters" aria-label="Topic filters">
        <label className="field field--grow">
          <span>Search topics</span>
          <input
            type="search"
            value={query}
            placeholder="e.g. relative clauses, inversion, collocations"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <label className="field">
          <span>Category</span>
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">All categories</option>
            {(categoriesState.data?.categories ?? []).map((entry) => (
              <option key={entry} value={entry}>
                {categoryLabel(entry)}
              </option>
            ))}
          </select>
        </label>
      </section>

      {coverage && !coverage.unrestricted && (
        <p className="notice">
          Offline bank: {coverage.covered_topic_count} topic
          {coverage.covered_topic_count === 1 ? "" : "s"} with verified exercises at {level}. Other
          topics are available once an LLM provider is configured.
        </p>
      )}

      {topicsState.loading && !topicsState.data ? (
        <Loading label="Loading topics…" />
      ) : topicsState.error ? (
        <ErrorPanel message={topicsState.error} onRetry={topicsState.reload} />
      ) : !topicsState.data || topicsState.data.length === 0 ? (
        <EmptyState
          title="No topics match these filters"
          action={
            <button
              type="button"
              className="button button--secondary"
              onClick={() => {
                setQuery("");
                setSearch("");
                setCategory("");
              }}
            >
              Clear filters
            </button>
          }
        >
          Try another search term or category.
        </EmptyState>
      ) : (
        <>
          <p className="muted result-count">
            {topicsState.data.length} topic{topicsState.data.length === 1 ? "" : "s"} at {level}
          </p>
          <div className="topic-grid">
            {topicsState.data.map((topic) => (
              <TopicCard
                key={topic.id}
                topic={topic}
                showAvailability={Boolean(coverage && !coverage.unrestricted)}
                available={Boolean(coverage?.topics[topic.id])}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
