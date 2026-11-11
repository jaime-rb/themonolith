export interface Level {
  code: string;
  name: string;
  exam_name: string;
  sort_order: number;
  topics_count: number;
}

export interface TopicSummary {
  id: string;
  name: string;
  description: string;
  category: string;
  difficulty: number;
  levels: string[];
  subtopics: string[];
  tags: string[];
  exercise_types: string[];
}

export interface TopicProgressSummary {
  attempts: number;
  correct: number;
  accuracy: number;
  mastery: number;
  confidence: number;
  streak: number;
  next_review_at: string | null;
}

export interface TopicDetail extends TopicSummary {
  level_requirements: Record<string, string[]>;
  prerequisites: string[];
  examples: Array<{ sentence?: string; note?: string } | string>;
  version: string;
  exercise_count: number;
  progress: TopicProgressSummary | null;
  related_topics: Array<{ topic_id: string; name: string; relation_type: string }>;
}

export interface ExerciseItem {
  id: string;
  position: number;
  item_type: string;
  prompt: string;
  options: string[];
  max_score: number;
  metadata: Record<string, unknown>;
}

export interface Exercise {
  id: string;
  level: string;
  skill: string;
  exam_type_id: string | null;
  part: number | null;
  exercise_type: string;
  title: string;
  instructions: string;
  context: string | null;
  difficulty: number;
  topics: string[];
  status: string;
  source: string;
  provider: string;
  model: string;
  item_count: number;
  items: ExerciseItem[];
  created_at: string;
}

export interface AttemptResultItem {
  item_id: string;
  position: number;
  prompt: string;
  options: string[];
  user_answer: string;
  is_correct: boolean;
  score: number;
  max_score: number;
  feedback: string;
  explanation: string;
  correct_answers: string[];
}

export interface SubmissionResult {
  exercise: {
    id: string;
    title: string;
    level: string;
    skill: string;
    exercise_type: string;
    part: number | null;
  };
  session_id: string | null;
  topics: Array<{ id: string; name: string }>;
  item_count: number;
  correct_count: number;
  score: number;
  max_score: number;
  percentage: number;
  results: AttemptResultItem[];
  submitted_at: string;
}

export interface AttemptSummary {
  id: string;
  exercise_id: string;
  exercise_title: string;
  level: string;
  skill: string;
  exercise_type: string;
  item_id: string;
  item_prompt: string;
  answer: string;
  is_correct: boolean;
  score: number;
  max_score: number;
  feedback: string;
  topics: string[];
  created_at: string | null;
}

export interface Recommendation {
  topic_id: string;
  name: string;
  level: string;
  category: string;
  reason: string;
  priority: number;
  mastery: number;
  attempts: number;
  due_at: string | null;
}

export interface Dashboard {
  level: string;
  totals: {
    attempts: number;
    correct: number;
    accuracy: number;
    study_sessions: number;
    exercises_practised: number;
  };
  by_level: Array<{ level: string; attempts: number; correct: number; accuracy: number }>;
  by_skill: Array<{ skill: string; attempts: number; correct: number; accuracy: number }>;
  weakest_topics: Array<{
    topic_id: string;
    name: string;
    category: string;
    mastery: number;
    accuracy: number;
    attempts: number;
    streak: number;
    next_review_at: string | null;
  }>;
  due_reviews: Array<{ topic_id: string; name: string; due_at: string; interval_days: number }>;
  due_review_count: number;
  recent_attempts: Array<{
    id: string;
    exercise_id: string;
    exercise_title: string;
    level: string;
    skill: string;
    item_prompt: string;
    answer: string;
    is_correct: boolean;
    score: number;
    max_score: number;
    topics: string[];
    created_at: string | null;
  }>;
  recommendations: Recommendation[];
}

export interface TopicProgressRow extends TopicProgressSummary {
  topic_id: string;
  name: string;
  category: string;
  mastery_label: string;
  incorrect: number;
  last_attempt_at: string | null;
}

export interface ErrorRecord {
  id: number;
  attempt_id: string;
  exercise_id: string;
  exercise_title: string;
  level: string;
  skill: string;
  item_id: string;
  item_prompt: string;
  user_answer: string;
  correct_answer: string;
  explanation: string;
  topic_id: string | null;
  topic_name: string | null;
  category: string;
  description: string;
  resolved: boolean;
  created_at: string | null;
}

export interface Coverage {
  level: string;
  provider: string;
  unrestricted: boolean;
  topics: Record<string, Record<string, number>>;
  covered_topic_count: number;
}

export interface StudySession {
  id: string;
  mode: string;
  level_code: string | null;
  target_exam: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Health {
  status: string;
  app: string;
  version: string;
  environment: string;
  llm_provider: string;
  counts: { topics: number; exercises: number; attempts: number };
}

export interface Objectives {
  level: string;
  version: string;
  objectives: Array<{
    id: string;
    statement: string;
    skill: string;
    topics: string[];
    success_criteria?: string;
  }>;
}

export interface ExamStructure {
  id: string;
  level: string;
  name: string;
  version: string;
  structure: Record<string, unknown>;
}
