import { Link } from "react-router-dom";
import type { TopicSummary } from "../types";
import { categoryLabel, relativeTime } from "../utils/format";
import { Badge, DifficultyDots, TagList } from "./ui";

export function TopicCard({
  topic,
  available,
  showAvailability = false,
  showLastPractice = false,
}: {
  topic: TopicSummary;
  available?: boolean;
  showAvailability?: boolean;
  /** Show when this topic was last practised, which the practice list sorts by. */
  showLastPractice?: boolean;
}) {
  const last = relativeTime(topic.last_practised_at);

  return (
    <Link to={`/topics/${topic.id}`} className="topic-card">
      <div className="topic-card__top">
        <Badge tone="info">{categoryLabel(topic.category)}</Badge>
        {/* Whether there is theory behind this topic. It is the first thing to
            know before choosing: "Lesson" means it can be read and then
            practised, "Extra" means practice only. */}
        <Badge tone={topic.has_lesson ? "success" : "neutral"}>
          {topic.has_lesson ? "Lesson" : "Extra"}
        </Badge>
        <DifficultyDots value={topic.difficulty} />
      </div>
      <h3>{topic.name}</h3>
      <p>{topic.description}</p>
      <TagList tags={topic.tags.slice(0, 4)} />
      {showLastPractice && (
        <p className={last ? "topic-card__last" : "topic-card__last topic-card__last--new"}>
          {last ?? "Sin practicar todavía"}
        </p>
      )}
      <div className="topic-card__footer">
        <span className="muted">{topic.exercise_types.length} formatos de ejercicio</span>
        {showAvailability && (
          <Badge tone={available ? "success" : "neutral"}>
            {available ? "Ejercicio disponible" : "Sin ejercicio en el banco"}
          </Badge>
        )}
      </div>
    </Link>
  );
}
