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
  const title = isCatalog ? "Gramática y vocabulario" : "Práctica";
  const subtitle = isCatalog
    ? `Explora el catálogo de ${level} por categoría, tema y subtema.`
    : `Elige un tema de ${level} para generar un ejercicio validado.`;

  const coverage = coverageState.data;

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
            {topicsState.data.length} {topicsState.data.length === 1 ? "tema" : "temas"} en {level}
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
