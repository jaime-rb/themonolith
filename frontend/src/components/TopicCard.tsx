import { Link } from "react-router-dom";
import type { TopicSummary } from "../types";
import { categoryLabel } from "../utils/format";
import { Badge, DifficultyDots, TagList } from "./ui";

export function TopicCard({
  topic,
  available,
  showAvailability = false,
}: {
  topic: TopicSummary;
  available?: boolean;
  showAvailability?: boolean;
}) {
  return (
    <Link to={`/topics/${topic.id}`} className="topic-card">
      <div className="topic-card__top">
        <Badge tone="info">{categoryLabel(topic.category)}</Badge>
        <DifficultyDots value={topic.difficulty} />
      </div>
      <h3>{topic.name}</h3>
      <p>{topic.description}</p>
      <TagList tags={topic.tags.slice(0, 4)} />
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
