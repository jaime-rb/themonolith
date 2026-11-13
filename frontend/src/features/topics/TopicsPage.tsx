import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { TopicCard } from "../../components/TopicCard";
import { EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import type { TopicSummary } from "../../types";
import { categoryLabel } from "../../utils/format";

/**
 * How the practice list is ordered.
 *
 * `priority` is the default and the reason this control exists: a topic never
 * practised comes before one practised months ago, and that comes before one
 * practised yesterday. It puts what needs attention at the top instead of
 * leaving the learner to scroll a list sorted by category.
 */
type SortMode = "priority" | "recent" | "name";

const SORT_OPTIONS: Array<{ value: SortMode; label: string }> = [
  { value: "priority", label: "Nuevos y más antiguos primero" },
  { value: "recent", label: "Practicados recientemente" },
  { value: "name", label: "Nombre (A–Z)" },
];

function practisedAt(topic: TopicSummary): number | null {
  if (!topic.last_practised_at) return null;
  const stamp = new Date(topic.last_practised_at).getTime();
  return Number.isNaN(stamp) ? null : stamp;
}

function sortTopics(topics: TopicSummary[], mode: SortMode): TopicSummary[] {
  const byName = (a: TopicSummary, b: TopicSummary) => a.name.localeCompare(b.name, "es");
  const sorted = [...topics];

  if (mode === "name") return sorted.sort(byName);

  return sorted.sort((a, b) => {
    const left = practisedAt(a);
    const right = practisedAt(b);
    if (left === null && right === null) return byName(a, b);
    if (mode === "priority") {
      // Never practised first, then the one practised longest ago.
      if (left === null) return -1;
      if (right === null) return 1;
      return left - right;
    }
    // Most recent first, and unpractised topics at the very end.
    if (left === null) return 1;
    if (right === null) return -1;
    return right - left;
  });
}

export function TopicsPage({ variant = "practice" }: { variant?: "practice" | "catalog" }) {
  const { level } = useLevel();
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [sort, setSort] = useState<SortMode>("priority");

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
  const title = isCatalog ? "Gramática y vocabulario" : "Práctica";
  const subtitle = isCatalog
    ? `Explora el catálogo de ${level} por categoría, tema y subtema.`
    : `Elige un tema de ${level} para generar un ejercicio validado.`;

  const coverage = coverageState.data;

  const topics = useMemo(
    () => sortTopics(topicsState.data ?? [], isCatalog ? "name" : sort),
    [topicsState.data, sort, isCatalog],
  );

  return (
    <div className="stack">
      <PageHeader
        title={title}
        subtitle={subtitle}
        actions={
          <Link to="/progress" className="button button--secondary">
            Ver progreso
          </Link>
        }
      />

      <section className="filters" aria-label="Filtros de temas">
        <label className="field field--grow">
          <span>Buscar temas</span>
          <input
            type="search"
            value={query}
            placeholder="p. ej. oraciones de relativo, inversión, colocaciones"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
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
        {!isCatalog && (
          <label className="field">
            <span>Ordenar por</span>
            <select
              value={sort}
              onChange={(event) => setSort(event.target.value as SortMode)}
            >
              {SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        )}
      </section>

      {coverage && !coverage.unrestricted && (
        <p className="notice">
          Banco local: {coverage.covered_topic_count}{" "}
          {coverage.covered_topic_count === 1 ? "tema" : "temas"} con ejercicios verificados en{" "}
          {level}. El resto de temas estarán disponibles al configurar un proveedor de LLM.
        </p>
      )}

      {topicsState.loading && !topicsState.data ? (
        <Loading label="Cargando temas…" />
      ) : topicsState.error ? (
        <ErrorPanel message={topicsState.error} onRetry={topicsState.reload} />
      ) : !topicsState.data || topicsState.data.length === 0 ? (
        <EmptyState
          title="Ningún tema coincide con estos filtros"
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
              Limpiar filtros
            </button>
          }
        >
          Prueba con otra búsqueda u otra categoría.
        </EmptyState>
      ) : (
        <>
          <p className="muted result-count">
            {topics.length} {topics.length === 1 ? "tema" : "temas"} en {level}
            {!isCatalog && sort === "priority" && (
              <>
                {" "}
                · sin practicar y los más antiguos primero
              </>
            )}
          </p>
          <div className="topic-grid">
            {topics.map((topic) => (
              <TopicCard
                key={topic.id}
                topic={topic}
                showAvailability={Boolean(coverage && !coverage.unrestricted)}
                available={Boolean(coverage?.topics[topic.id])}
                showLastPractice={!isCatalog}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
