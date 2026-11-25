import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Markdown } from "../../components/Markdown";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { levelCefr, useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { ApiError, api } from "../../services/api";
import type { GuideExplanation, Lesson, LessonSection } from "../../types";
import { categoryLabel, relativeTime } from "../../utils/format";
import { orderedGuideBlocks } from "../../utils/guide";

/**
 * Lessons: the imported grammar syllabus.
 *
 * The screen lists every block of the grammar guide for the level the learner
 * has selected, in the order the guide teaches them — categories and blocks are
 * not sorted, because that order is the course. Other levels are not listed:
 * mixing A1 and C1 into one page made it impossible to tell what the current
 * course actually is. Each block heading reports when it was last practised,
 * which is the question a learner asks when deciding what to study next.
 *
 * Opening a block generates its explanation the first time and reads the stored
 * copy afterwards. Practice starts from the same block, including the blocks the
 * exercise catalogue has no topic for.
 */
/**
 * Which block the learner should open next, and which one to review.
 *
 * "Terminado" means practised at least once: it is the only completion signal
 * the guide has, and inventing a stronger one would mark a block as done for
 * being opened and read. When nothing is pending the suggestion is the block
 * that has gone longest without practice, which is a useful next step instead of
 * a dead end.
 *
 * Pure and exported so the branch for a fully practised syllabus can be checked
 * without practising a whole level first.
 */
export function nextBlockToStudy<T extends { last_practised_at: string | null }>(
  blocks: T[],
): { next: T | null; review: T | null } {
  const next = blocks.find((block) => !block.last_practised_at) ?? null;
  if (next !== null || blocks.length === 0) {
    return { next, review: null };
  }
  const review = blocks.reduce((oldest, block) =>
    (block.last_practised_at ?? "") < (oldest.last_practised_at ?? "") ? block : oldest,
  );
  return { next: null, review };
}

export function LessonsPage() {
  const { language, level } = useLevel();
  const [params, setParams] = useSearchParams();

  // "B1:present-continuous" or "NO:B1:present-continuous": the level is
  // everything before the last colon, because a Norwegian key contains one.
  const selected = parseBlockParam(params.get("block"));
  const selectedLesson = params.get("lesson");

  // Only the level being practised. The level change re-fetches, so the list
  // always matches the selector in the header.
  const guideState = useAsync(
    () => api.guideLessons({ language, level }),
    [language, level],
  );
  const guide = guideState.data;
  const closeTo = useCallback(() => setParams({}, { replace: true }), [setParams]);

  // The guide in teaching order, flattened once. The continuation card and the
  // list must agree on what "next" means, so both read this one array. The
  // helper is shared with the practice screen, which offers the same "next".
  const orderedBlocks = useMemo(() => orderedGuideBlocks(guide), [guide]);

  const { next: nextBlock, review: reviewBlock } = nextBlockToStudy(orderedBlocks);
  const continueBlock = nextBlock ?? reviewBlock;
  // A pending block whose theory is already written does not need opening: the
  // next thing to do is practise it. Otherwise opening it is the next step.
  const continueToPractice = Boolean(nextBlock?.has_explanation);

  if (selected) {
    return (
      <GuideBlockView
        level={selected.level}
        slug={selected.slug}
        language={language}
        onClose={closeTo}
        onPractised={() => guideState.reload()}
      />
    );
  }

  if (selectedLesson) {
    return <CuratedLessonView slug={selectedLesson} onClose={closeTo} />;
  }

  return (
    <div className="stack">
      <PageHeader
        title="Lecciones"
        subtitle="El temario de gramática, en el orden en que se enseña. Abre un bloque para leer la explicación y practicarlo después."
      />

      {continueBlock && (
        <section className="panel panel--accent guide-continue">
          <div className="guide-continue__body">
            <span className="guide-continue__eyebrow">
              {nextBlock ? "Continuar con" : "Toca repasar"}
            </span>
            <h2>{continueBlock.topic}</h2>
            <p className="muted">
              {!nextBlock
                ? `Ya has practicado todos los bloques de ${levelCefr(level)}. Este es el que lleva más tiempo sin repasar.`
                : continueToPractice
                  ? `${continueBlock.category} · la explicación ya está escrita, así que puedes ir directo a practicarlo.`
                  : `${continueBlock.category} · el primer bloque del temario que todavía no has practicado.`}
            </p>
          </div>
          {continueToPractice ? (
            <Link
              to={`/practice/guide/${encodeURIComponent(continueBlock.level)}/${encodeURIComponent(continueBlock.slug)}`}
              className="button"
            >
              Practicar
            </Link>
          ) : (
            <button
              type="button"
              className={nextBlock ? "button" : "button button--secondary"}
              onClick={() =>
                setParams(
                  { block: `${continueBlock.level}:${continueBlock.slug}` },
                  { replace: true },
                )
              }
            >
              {nextBlock ? "Empezar" : "Repasar"}
            </button>
          )}
        </section>
      )}

      {guideState.loading && !guide ? (
        <Loading label="Cargando el temario…" />
      ) : guideState.error ? (
        <ErrorPanel message={guideState.error} onRetry={guideState.reload} />
      ) : !guide || guide.sections.length === 0 ? (
        <EmptyState title={`No hay temario de gramática para ${levelCefr(level)}`}>
          {guide?.requested_level
            ? "Cambia el nivel de práctica en la cabecera para ver el temario de ese nivel."
            : "Cambia de idioma en la cabecera o importa las guías de gramática de ese idioma."}
        </EmptyState>
      ) : (
        guide.sections.map((section) => (
          <section key={section.level} className="stack">
            <h2 className="guide-level">Nivel {levelCefr(section.level)}</h2>
            {section.categories.map((category) => (
              <section className="panel" key={`${section.level}-${category.name}`}>
                <div className="panel__header">
                  <div>
                    <h3>{category.name}</h3>
                    <p>
                      {category.blocks.length}{" "}
                      {category.blocks.length === 1 ? "bloque" : "bloques"}
                    </p>
                  </div>
                </div>
                <ul className="structure-list">
                  {category.blocks.map((block) => {
                    const done = Boolean(block.last_practised_at);
                    return (
                      <li key={`${block.level}-${block.slug}`} className="structure">
                        <div>
                          <strong>{block.topic}</strong>
                          <LastPractised value={block.last_practised_at} />
                        </div>
                        <button
                          type="button"
                          // A practised block offers "Repasar" in a quieter tone:
                          // the primary action on this screen is the next new
                          // block, and a wall of identical buttons hides it.
                          className={
                            done ? "button button--small button--secondary" : "button button--small"
                          }
                          onClick={() =>
                            setParams({ block: `${block.level}:${block.slug}` }, { replace: true })
                          }
                        >
                          {done ? "Repasar" : "Abrir"}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </section>
        ))
      )}
    </div>
  );
}

/** "Last practised" as a phrase, or an honest "not yet". */
function LastPractised({ value }: { value: string | null }) {
  const label = relativeTime(value);
  return (
    <span className={label ? "muted" : "muted guide-block__never"}>
      {label ?? "Sin practicar todavía"}
    </span>
  );
}

/**
 * One block: its explanation, generated on open.
 *
 * A block is opened to be read, so the text has to be there. The first open
 * generates it and stores it; every later open reads the stored copy, which is
 * fast enough that the learner never sees a placeholder. Opening the same block
 * twice in one visit does not call the model twice: `attempted` remembers it.
 */
function GuideBlockView({
  level,
  slug,
  language,
  onClose,
  onPractised,
}: {
  level: string;
  slug: string;
  language: string;
  onClose: () => void;
  onPractised: () => void;
}) {
  const blockState = useAsync(
    () => api.guideBlock(level, slug, language),
    [level, slug, language],
  );
  const [explanation, setExplanation] = useState<GuideExplanation | null>(null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Identity of the block on screen. `attempted` holds the one whose generation
  // has already been started, so re-renders and the cached fetch settling do not
  // fire a second paid call for the same text.
  const blockKey = `${language}:${level}:${slug}`;
  const attempted = useRef<string | null>(null);

  const generate = useCallback(async () => {
    setGenerating(true);
    setError(null);
    try {
      setExplanation(await api.explainGuideBlock(level, slug, language));
    } catch (caught) {
      const message =
        caught instanceof ApiError && caught.status === 503
          ? "No hay un modelo configurado para generar la explicación. Revisa la configuración."
          : caught instanceof Error
            ? caught.message
            : "No se pudo generar la explicación";
      setError(message);
    } finally {
      setGenerating(false);
    }
  }, [level, slug, language]);

  // Moving to another block must not show the previous one's text, and must be
  // allowed to generate again: the ref is what makes that possible.
  useEffect(() => {
    setExplanation(null);
    setError(null);
    attempted.current = null;
  }, [blockKey]);

  // Generate on open. `useAsync` keeps the previous block's data while the new
  // one loads, so the loaded payload is checked against the block on screen
  // before it is trusted: without that, switching blocks quickly could cache one
  // explanation under another block's title.
  useEffect(() => {
    const loaded = blockState.data;
    if (!loaded || loaded.slug !== slug || loaded.level !== level) return;
    if (loaded.generated) {
      setExplanation(loaded);
      return;
    }
    if (attempted.current === blockKey) return;
    attempted.current = blockKey;
    void generate();
  }, [blockState.data, blockKey, level, slug, generate]);

  const block = explanation ?? blockState.data;

  return (
    <div className="stack">
      <button type="button" className="text-link" onClick={onClose}>
        ← Volver al temario
      </button>

      <PageHeader
        title={block?.topic ?? slug}
        subtitle={block?.category ? `${levelCefr(level)} · ${block.category}` : levelCefr(level)}
      />

      {block && block.subtopics.length > 0 ? (
        <div className="chip-row">
          {block.subtopics.map((subtopic) => (
            <Badge key={subtopic} tone="neutral">
              {subtopic}
            </Badge>
          ))}
        </div>
      ) : block && block.description ? (
        // Guides that describe a block in one sentence instead of listing
        // subtopics (the Norwegian ones) still say what it covers.
        <p className="muted">{block.description}</p>
      ) : null}

      {error && <ErrorPanel message={error} onRetry={() => void generate()} />}

      {blockState.loading && !block ? (
        <Loading label="Cargando el bloque…" />
      ) : blockState.error ? (
        <ErrorPanel message={blockState.error} onRetry={blockState.reload} />
      ) : explanation?.markdown ? (
        <section className="panel lesson guide-explanation">
          <Markdown text={explanation.markdown} />
          <p className="muted guide-explanation__meta">
            Explicación generada por {explanation.model || explanation.provider} y guardada para
            futuras visitas.
          </p>
        </section>
      ) : error ? null : (
        // Either the first generation is running or it is about to start; the
        // block is already on screen, so the page never looks empty.
        <Loading
          label={
            generating
              ? "Generando la explicación… puede tardar unos segundos"
              : "Preparando la explicación…"
          }
        />
      )}

      {/* The exercise comes after the theory, not before it: the learner reads
          the rule first and then applies it. It is not in the header, where it
          competed with the title, and it stays available even if the
          explanation could not be generated. */}
      <div className="button-row">
        <Link
          to={`/practice/guide/${encodeURIComponent(level)}/${encodeURIComponent(slug)}`}
          className="button"
          onClick={onPractised}
        >
          Practicar este tema →
        </Link>
      </div>
    </div>
  );
}

/**
 * A hand-written lesson, kept reachable from the practice screen.
 *
 * The syllabus listing is the guide now, but the curated lessons still exist and
 * practice offers them as "read this first". Their URLs are `/lessons?lesson=…`
 * and must keep working.
 */
function CuratedLessonView({ slug, onClose }: { slug: string; onClose: () => void }) {
  const { level } = useLevel();
  const listState = useAsync(() => api.lessons({ level }), [level]);
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const match = listState.data?.find((entry) => entry.slug === slug);
    if (!match) return;
    api
      .lesson(match.id)
      .then(setLesson)
      .catch((caught: unknown) =>
        setError(caught instanceof Error ? caught.message : "No se pudo abrir la lección"),
      );
  }, [listState.data, slug]);

  return (
    <div className="stack">
      <button type="button" className="text-link" onClick={onClose}>
        ← Volver al temario
      </button>
      {error && <ErrorPanel message={error} />}
      {!lesson ? (
        <Loading label="Cargando la lección…" />
      ) : (
        <>
          <PageHeader title={lesson.title} subtitle={lesson.summary} />
          <section className="panel lesson">
            <div className="lesson__meta">
              <Badge tone="info">{levelCefr(lesson.level)}</Badge>
              <Badge tone="neutral">{categoryLabel(lesson.task_type)}</Badge>
              <span className="muted">{lesson.estimated_minutes} min de lectura</span>
            </div>
            <LessonBody sections={lesson.sections} />
          </section>
        </>
      )}
    </div>
  );
}

/** Split "NO:B1:present-continuous" into its level and its block. */
function parseBlockParam(value: string | null): { level: string; slug: string } | null {
  if (!value) return null;
  const cut = value.lastIndexOf(":");
  if (cut <= 0 || cut === value.length - 1) return null;
  return { level: value.slice(0, cut), slug: value.slice(cut + 1) };
}

/**
 * Render a hand-written lesson body.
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
