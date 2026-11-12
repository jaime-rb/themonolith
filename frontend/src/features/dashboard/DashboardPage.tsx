import { Link } from "react-router-dom";
import { useLevel } from "../../context/LevelContext";
import { useProfile } from "../../context/ProfileContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import {
  categoryLabel,
  formatDate,
  masteryTone,
  percent,
  reasonLabel,
  reasonTone,
} from "../../utils/format";
import {
  Badge,
  EmptyState,
  ErrorPanel,
  Loading,
  MasteryBar,
  PageHeader,
  StatCard,
} from "../../components/ui";

export function DashboardPage() {
  const { level, levels } = useLevel();
  const { profile } = useProfile();
  const { data, loading, error, reload } = useAsync(() => api.dashboard(level), [level]);

  const examName = levels.find((entry) => entry.code === level)?.exam_name ?? level;
  const goal = profile?.target_exam
    ? profile.target_exam.replace(/_/g, " ").toLowerCase()
    : null;

  if (loading && !data) return <Loading label="Loading your dashboard…" />;
  if (error && !data) return <ErrorPanel message={error} onRetry={reload} />;
  if (!data) return null;

  const hasActivity = data.totals.attempts > 0;

  return (
    <div className="stack">
      <PageHeader
        title="Your training dashboard"
        subtitle={`Practice level ${level} (${examName})${
          goal ? ` · preparing towards ${goal}` : " · no exam goal selected"
        }`}
        actions={
          <Link to="/session" className="button">
            Start adaptive session
          </Link>
        }
      />

      <section className="stat-grid" aria-label="Performance summary">
        <StatCard label="Questions answered" value={data.totals.attempts} helper={`${data.totals.exercises_practised} exercises`} />
        <StatCard label="Overall accuracy" value={percent(data.totals.accuracy)} helper={`${data.totals.correct} correct`} />
        <StatCard label="Study sessions" value={data.totals.study_sessions} helper="All levels" />
        <StatCard label="Reviews due" value={data.due_review_count} helper={`At level ${level}`} />
      </section>

      {!hasActivity && (
        <section className="panel panel--accent">
          <h2>Let's establish a baseline</h2>
          <p>
            Choose a topic and complete one exercise. Every answer updates your mastery estimate,
            your error bank and the next review date.
          </p>
          <div className="button-row">
            <Link to="/session" className="button">
              Start an adaptive session
            </Link>
            <Link to="/practice" className="button button--secondary">
              Choose a single topic
            </Link>
          </div>
        </section>
      )}

      <div className="columns">
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Recommended next</h2>
              <p>Selected from your mastery, errors and review schedule.</p>
            </div>
          </div>
          {data.recommendations.length === 0 ? (
            <EmptyState title="No recommendation yet">
              Complete an exercise to unlock adaptive suggestions.
            </EmptyState>
          ) : (
            <ul className="recommendation-list">
              {data.recommendations.map((item) => (
                <li key={item.topic_id} className="recommendation">
                  <div className="recommendation__main">
                    <div className="recommendation__title">
                      <strong>{item.name}</strong>
                      <Badge tone={reasonTone(item.reason)}>{reasonLabel(item.reason)}</Badge>
                    </div>
                    <span className="muted">
                      {categoryLabel(item.category)} · {item.attempts} attempt{item.attempts === 1 ? "" : "s"}
                    </span>
                    <MasteryBar value={item.mastery} />
                  </div>
                  <Link to={`/practice/${item.topic_id}`} className="button button--small">
                    Practise
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Weakest topics</h2>
              <p>Lowest estimated mastery at {level}.</p>
            </div>
            <Link to="/progress" className="text-link">
              Full progress
            </Link>
          </div>
          {data.weakest_topics.length === 0 ? (
            <EmptyState title="No topic data yet">
              Your weakest topics will appear after your first answers.
            </EmptyState>
          ) : (
            <ul className="rank-list">
              {data.weakest_topics.map((topic) => (
                <li key={topic.topic_id}>
                  <div className="rank-list__head">
                    <Link to={`/topics/${topic.topic_id}`}>{topic.name}</Link>
                    <Badge tone={masteryTone(topic.mastery)}>{percent(topic.mastery)} mastery</Badge>
                  </div>
                  <MasteryBar value={topic.mastery} showValue={false} />
                  <span className="muted">
                    {topic.attempts} attempts · {percent(topic.accuracy)} accuracy
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {data.due_reviews.length > 0 && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Due for review</h2>
              <p>Spaced repetition brings these topics back at the right time.</p>
            </div>
          </div>
          <div className="chip-row">
            {data.due_reviews.map((review) => (
              <Link key={review.topic_id} to={`/practice/${review.topic_id}`} className="chip">
                {review.name}
                <span className="muted"> · {formatDate(review.due_at)}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <div className="columns">
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Accuracy by skill</h2>
              <p>All levels combined.</p>
            </div>
          </div>
          {data.by_skill.length === 0 ? (
            <EmptyState title="No skill data yet" />
          ) : (
            <ul className="bar-list">
              {data.by_skill.map((skill) => (
                <li key={skill.skill}>
                  <div className="bar-list__head">
                    <span>{categoryLabel(skill.skill)}</span>
                    <span className="muted">
                      {percent(skill.accuracy)} · {skill.attempts} answers
                    </span>
                  </div>
                  <div className="meter">
                    <div className="meter__fill" style={{ width: percent(skill.accuracy) }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Recent activity</h2>
              <p>Your latest corrections.</p>
            </div>
            <Link to="/history" className="text-link">
              History
            </Link>
          </div>
          {data.recent_attempts.length === 0 ? (
            <EmptyState title="Nothing here yet">
              Answer a few questions to see your activity.
            </EmptyState>
          ) : (
            <ul className="activity-list">
              {data.recent_attempts.map((attempt) => (
                <li key={attempt.id}>
                  <span
                    className={`activity-list__status activity-list__status--${
                      attempt.is_correct ? "correct" : "incorrect"
                    }`}
                    aria-label={attempt.is_correct ? "Correct" : "Incorrect"}
                  >
                    {attempt.is_correct ? "✓" : "×"}
                  </span>
                  <div>
                    <strong>{attempt.exercise_title}</strong>
                    <p className="muted">{attempt.item_prompt}</p>
                    <span className="muted">
                      {attempt.level} · {formatDate(attempt.created_at)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
