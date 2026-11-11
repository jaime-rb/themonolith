import { Link, useParams } from "react-router-dom";
import { Badge, DifficultyDots, EmptyState, ErrorPanel, Loading, MasteryBar } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { categoryLabel, formatDay, masteryLabel, percent } from "../../utils/format";

export function TopicDetailPage() {
  const { topicId } = useParams<{ topicId: string }>();
  const { level } = useLevel();

  const topicState = useAsync(() => api.topic(topicId as string), [topicId]);
  const coverageState = useAsync(() => api.coverage(level), [level]);
  const objectivesState = useAsync(() => api.objectives(level), [level]);

  if (!topicId) {
    return (
      <EmptyState
        title="Topic not specified"
        action={
          <Link to="/practice" className="button">
            Back to practice
          </Link>
        }
      />
    );
  }
  if (topicState.loading && !topicState.data) return <Loading label="Loading topic…" />;
  if (topicState.error) return <ErrorPanel message={topicState.error} onRetry={topicState.reload} />;
  const topic = topicState.data;
  if (!topic) return null;

  const coverage = coverageState.data;
  const levelSupported = topic.levels.includes(level);
  const available = Boolean(coverage && (coverage.unrestricted || coverage.topics[topic.id]));
  const focus = topic.level_requirements[level] ?? [];
  const objectives = (objectivesState.data?.objectives ?? []).filter((objective) =>
    objective.topics.includes(topic.id),
  );
  const relatedNames = new Map(topic.related_topics.map((item) => [item.topic_id, item.name]));

  const practiceDisabledReason = !levelSupported
    ? `This topic is not part of the ${level} catalogue.`
    : !available
      ? "The offline bank has no verified exercise for this topic yet."
      : null;

  return (
    <div className="stack">
      <Link to="/practice" className="text-link">
        ← Back to topics
      </Link>

      <div className="detail-hero">
        <div>
          <div className="detail-hero__meta">
            <Badge tone="info">{categoryLabel(topic.category)}</Badge>
            <span className="muted">Levels: {topic.levels.join(", ")}</span>
            <DifficultyDots value={topic.difficulty} />
          </div>
          <h1>{topic.name}</h1>
          <p>{topic.description}</p>
        </div>
        <aside className="detail-action">
          {practiceDisabledReason ? (
            <>
              <span className="button is-disabled" aria-disabled="true">
                Start practice
              </span>
              <p className="muted">{practiceDisabledReason}</p>
              {!available && levelSupported && (
                <Link to="/grammar-vocabulary" className="text-link">
                  Find another topic
                </Link>
              )}
            </>
          ) : (
            <>
              <Link to={`/practice/${topic.id}`} className="button">
                Start practice
              </Link>
              <p className="muted">
                {topic.exercise_count > 0
                  ? `${topic.exercise_count} exercise${topic.exercise_count === 1 ? "" : "s"} already generated`
                  : "A fresh exercise will be generated and validated."}
              </p>
            </>
          )}
        </aside>
      </div>

      <div className="columns columns--wide">
        <div className="stack">
          {!levelSupported && (
            <div className="notice notice--warning">
              This topic is also available at {topic.levels.join(", ")}. Switch the level selector to
              practise it.
            </div>
          )}

          <section className="panel">
            <h2>What {level} expects</h2>
            {focus.length > 0 ? (
              <ul className="check-list">
                {focus.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            ) : (
              <p className="muted">No level-specific focus recorded for {level}.</p>
            )}
            {topic.subtopics.length > 0 && (
              <>
                <h3>Subtopics</h3>
                <div className="chip-row">
                  {topic.subtopics.map((subtopic) => (
                    <span key={subtopic} className="chip chip--static">
                      {subtopic}
                    </span>
                  ))}
                </div>
              </>
            )}
            <h3>Compatible exercise formats</h3>
            <div className="chip-row">
              {topic.exercise_types.map((type) => (
                <span key={type} className="chip chip--static">
                  {categoryLabel(type)}
                </span>
              ))}
            </div>
          </section>

          {topic.examples.length > 0 && (
            <section className="panel">
              <h2>Reference examples</h2>
              <ul className="example-list">
                {topic.examples.map((example, index) => {
                  if (typeof example === "string") {
                    return <li key={`${example}-${index}`}>{example}</li>;
                  }
                  return (
                    <li key={`${example.sentence ?? "example"}-${index}`}>
                      <strong>{example.sentence}</strong>
                      {example.note && <span className="muted">{example.note}</span>}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}

          {objectives.length > 0 && (
            <section className="panel">
              <h2>Learning objectives</h2>
              <ul className="objective-list">
                {objectives.map((objective) => (
                  <li key={objective.id}>
                    <Badge tone="neutral">{objective.skill}</Badge>
                    <div>
                      <strong>{objective.statement}</strong>
                      {objective.success_criteria && (
                        <p className="muted">{objective.success_criteria}</p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {topic.prerequisites.length > 0 && (
            <section className="panel">
              <h2>Builds on</h2>
              <div className="chip-row">
                {topic.prerequisites.map((prerequisite) => (
                  <Link key={prerequisite} to={`/topics/${prerequisite}`} className="chip">
                    {relatedNames.get(prerequisite) ?? prerequisite}
                  </Link>
                ))}
              </div>
            </section>
          )}
        </div>

        <aside className="stack">
          <section className="panel">
            <h2>Your progress</h2>
            {topic.progress ? (
              <div className="stack stack--tight">
                <div className="progress-headline">
                  <strong>{percent(topic.progress.mastery)} mastery</strong>
                  <Badge
                    tone={
                      topic.progress.mastery >= 0.8
                        ? "success"
                        : topic.progress.mastery >= 0.55
                          ? "warning"
                          : "danger"
                    }
                  >
                    {masteryLabel(topic.progress.mastery)}
                  </Badge>
                </div>
                <MasteryBar value={topic.progress.mastery} showValue={false} />
                <dl className="facts">
                  <div>
                    <dt>Attempts</dt>
                    <dd>{topic.progress.attempts}</dd>
                  </div>
                  <div>
                    <dt>Accuracy</dt>
                    <dd>{percent(topic.progress.accuracy)}</dd>
                  </div>
                  <div>
                    <dt>Streak</dt>
                    <dd>{topic.progress.streak}</dd>
                  </div>
                  <div>
                    <dt>Next review</dt>
                    <dd>{formatDay(topic.progress.next_review_at)}</dd>
                  </div>
                </dl>
              </div>
            ) : (
              <p className="muted">No attempts yet. Your first exercise sets a baseline.</p>
            )}
          </section>

          {topic.related_topics.length > 0 && (
            <section className="panel">
              <h2>Related content</h2>
              <ul className="link-list">
                {topic.related_topics.map((item) => (
                  <li key={`${item.relation_type}-${item.topic_id}`}>
                    <Link to={`/topics/${item.topic_id}`}>{item.name}</Link>
                    <span className="muted"> · {categoryLabel(item.relation_type)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="panel">
            <h2>Metadata</h2>
            <dl className="facts facts--single">
              <div>
                <dt>Catalogue id</dt>
                <dd className="mono">{topic.id}</dd>
              </div>
              <div>
                <dt>Version</dt>
                <dd>{topic.version}</dd>
              </div>
              <div>
                <dt>Exercise types</dt>
                <dd>{topic.exercise_types.join(", ")}</dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </div>
  );
}
