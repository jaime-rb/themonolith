import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { levelCefr, useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import type { Lesson, LessonSection, LessonSummary } from "../../types";
import { categoryLabel } from "../../utils/format";

/**
 * Lessons: the theory a task assumes.
 *
 * Every exercise tests something the learner is expected to know, and until now
 * there was nothing to study: a generated item on verb-second order assumed
 * verb-second order and explained it only after being answered wrongly. A lesson
 * is that explanation, attached to the topic it covers, so a topic can be read
 * *before* it is practised.
 *
 * The body is a list of typed blocks rather than HTML, so the renderer owns the
 * typography and the same content can be printed or exported later.
 */
export function LessonsPage() {
  const { level } = useLevel();
  const [params, setParams] = useSearchParams();
  const selectedSlug = params.get("lesson");

  const listState = useAsync(() => api.lessons({ level }), [level]);
  const lessons = listState.data ?? [];

  const [open, setOpen] = useState<Lesson | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [loadingOne, setLoadingOne] = useState(false);

  const load = useCallback(
    async (summary: LessonSummary) => {
      setLoadingOne(true);
      setOpenError(null);
      try {
        setOpen(await api.lesson(summary.id));
        setParams({ lesson: summary.slug }, { replace: true });
      } catch (caught) {
        setOpenError(caught instanceof Error ? caught.message : "No se pudo abrir la lección");
      } finally {
        setLoadingOne(false);
      }
    },
    [setParams],
  );

  // A lesson URL is shareable, so opening one by slug is what makes a link work.
  useEffect(() => {
    if (!selectedSlug || open?.slug === selectedSlug || lessons.length === 0) return;
    const match = lessons.find((entry) => entry.slug === selectedSlug);
    if (match) void load(match);
  }, [selectedSlug, lessons, open?.slug, load]);

  const close = () => {
    setOpen(null);
    setParams({}, { replace: true });
  };

  const grouped = useMemo(() => {
    const byTask = new Map<string, LessonSummary[]>();
    for (const lesson of lessons) {
      const key = lesson.task_type;
      byTask.set(key, [...(byTask.get(key) ?? []), lesson]);
    }
    return [...byTask.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [lessons]);

  if (open) {
    return (
      <div className="stack">
        <PageHeader
          title={open.title}
          subtitle={open.summary}
          actions={
            <button type="button" className="button button--secondary" onClick={close}>
              Volver a las lecciones
            </button>
          }
        />
        <section className="panel lesson">
          <div className="lesson__meta">
            <Badge tone="info">{levelCefr(open.level)}</Badge>
            <Badge tone="neutral">{categoryLabel(open.task_type)}</Badge>
            <span className="muted">
              {open.estimated_minutes} min de lectura
              {open.topic_id ? ` · ${open.topic_id}` : ""}
            </span>
          </div>
          <LessonBody sections={open.sections} />
        </section>
      </div>
    );
  }

  return (
    <div className="stack">
      <PageHeader
        title="Lecciones"
        subtitle="La teoría que cada tarea da por sabida. Léela antes de practicar el tema: las tareas se resuelven a partir de estas reglas."
      />

      {openError && <ErrorPanel message={openError} />}

      {listState.loading && !listState.data ? (
        <Loading label="Cargando lecciones…" />
      ) : listState.error ? (
        <ErrorPanel message={listState.error} onRetry={listState.reload} />
      ) : lessons.length === 0 ? (
        <EmptyState title="Todavía no hay lecciones en este nivel">
          Busca un tema en Práctica y se ofrecerá la lección cuando exista, o cambia de nivel.
        </EmptyState>
      ) : (
        grouped.map(([taskType, rows]) => (
          <section className="panel" key={taskType}>
            <div className="panel__header">
              <div>
                <h2>{categoryLabel(taskType)}</h2>
                <p>
                  {rows.length} {rows.length === 1 ? "lección" : "lecciones"}
                </p>
              </div>
            </div>
            <ul className="structure-list">
              {rows.map((lesson) => (
                <li key={lesson.id} className="structure">
                  <div>
                    <strong>{lesson.title}</strong>
                    <span className="muted">
                      {lesson.summary} · {lesson.estimated_minutes} min
                      {/* The topic id is shown as-is: it is a stable identifier
                          (\`NO_V2_WORD_ORDER\`), and prettifying it produced
                          nonsense like "No V2 Word Order". */}
                      {lesson.topic_id ? ` · ${lesson.topic_id}` : ""}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="button button--small"
                    disabled={loadingOne}
                    onClick={() => void load(lesson)}
                  >
                    Leer
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
    </div>
  );
}

/**
 * Render the lesson body.
 *
 * Each block kind has one presentation, so a new lesson cannot invent a layout
 * the app has not been designed for. An unknown kind is skipped rather than
 * throwing: the backend rejects them at import, but a stale row must not break
 * the page.
 */
export function LessonBody({ sections }: { sections: LessonSection[] }) {
  return (
    <div className="lesson__body">
      {sections.map((section, index) => {
        switch (section.kind) {
          case "paragraph":
            return (
              <div key={index} className="lesson__para">
                {section.title && <h3>{section.title}</h3>}
                <p>{section.text}</p>
              </div>
            );

          case "rule":
            return (
              <div key={index} className="lesson__rule">
                {section.title && <h3>{section.title}</h3>}
                <ul>
                  {section.items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            );

          case "examples":
            return (
              <div key={index} className="lesson__examples">
                {section.title && <h3>{section.title}</h3>}
                <ul>
                  {section.items.map((item) => (
                    <li key={item}>
                      <code>{item}</code>
                    </li>
                  ))}
                </ul>
              </div>
            );

          case "table":
            return (
              <div key={index} className="lesson__table">
                {section.title && <h3>{section.title}</h3>}
                <table>
                  {section.headers.length > 0 && (
                    <thead>
                      <tr>
                        {section.headers.map((header) => (
                          <th key={header}>{header}</th>
                        ))}
                      </tr>
                    </thead>
                  )}
                  <tbody>
                    {section.rows.map((row, rowIndex) => (
                      <tr key={rowIndex}>
                        {row.map((cell, cellIndex) => (
                          <td key={cellIndex}>{cell}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );

          case "steps":
            return (
              <div key={index} className="lesson__steps">
                {section.title && <h3>{section.title}</h3>}
                <ol>
                  {section.steps.map((step) => (
                    <li key={step}>{step}</li>
                  ))}
                </ol>
              </div>
            );

          case "warning":
          case "tip":
            return (
              <aside
                key={index}
                className={`notice ${section.kind === "warning" ? "notice--warning" : "notice--info"}`}
              >
                <strong>{section.title ?? (section.kind === "warning" ? "Ojo" : "Consejo")}</strong>
                <p>{section.text}</p>
              </aside>
            );

          default:
            return null;
        }
      })}
    </div>
  );
}
