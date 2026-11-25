export interface Level {
  code: string;
  name: string;
  exam_name: string;
  /** "en" or "no": which language this band belongs to. */
  language: string;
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
  /** Null when this profile has never answered anything on the topic. */
  last_practised_at: string | null;
  /**
   * True when a lesson explains this topic at the level being studied. The UI
   * tags those "Lesson" and the rest "Extra": a topic either has theory behind
   * it or it is practice only.
   */
  has_lesson: boolean;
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
  objectives: string[];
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
  recent_activities: Array<{
    exercise_id: string;
    exercise_title: string;
    level: string;
    skill: string;
    exercise_type: string;
    correct: number;
    total: number;
    accuracy: number;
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
  plan: PlanStep[];
  summary: { size: number; reasons: Record<string, number>; created_at: string } | null;
}

export interface PlanStep {
  position: number;
  // Null for the extra kinds, which hang off a structure or a word instead of a
  // topic. "topic" generates an exercise on topic_id; "rephrasing" a key word
  // transformation for structure_id; "vocabulary" one word review on entry_id.
  topic_id: string | null;
  topic_name: string;
  category: string;
  exercise_type: string;
  reason: string;
  mastery: number;
  attempts: number;
  kind: "topic" | "rephrasing" | "vocabulary";
  structure_id: number | null;
  entry_id: number | null;
}

export interface ExamOption {
  id: string;
  level: string;
  name: string;
  version: string;
}

export interface WritingTask {
  id: string;
  level: string;
  part: number;
  task_type: string;
  title: string;
  instructions: string;
  min_words: number;
  max_words: number;
  recommended_minutes: number;
  criteria: string[];
  topics: string[];
}

export interface WritingCriterion {
  criterion: string;
  band: number;
  label: string;
  comment: string;
  evidence: string[];
}

export interface WritingEvaluation {
  criteria: WritingCriterion[];
  overall: {
    band: number;
    label: string;
    summary: string;
    strength: string | null;
    weakest: string | null;
    improvements: string[];
    confidence: string;
    disclaimer: string;
  };
  statistics: {
    words: number;
    sentences: number;
    paragraphs: number;
    average_sentence_words: number;
    sentence_length_stdev: number;
    lexical_diversity: number;
    linkers: string[];
    contractions: string[];
    informal_markers: string[];
    suspected_spelling: string[];
    repeated_words: string[];
    lowercase_pronoun: number;
    capitalized_sentence_ratio: number;
    stance_markers: string[];
    past_markers: string[];
    min_words: number;
    max_words: number;
  };
  provider: string;
  model: string;
  criteria_version: string;
}

export interface WritingSubmission {
  id: string;
  task_id: string;
  task_title: string;
  level: string;
  part: number;
  task_type: string;
  instructions: string;
  text: string;
  word_count: number;
  min_words: number;
  max_words: number;
  version: number;
  root_id: string | null;
  previous_id: string | null;
  created_at: string | null;
  evaluation: WritingEvaluation | null;
}

export interface WritingComparison {
  current: string;
  previous: string | null;
  word_count?: { previous: number; current: number; delta: number };
  overall?: { previous: number; current: number };
  changes: Array<{
    criterion: string;
    previous: number | null;
    current: number | null;
    delta: number;
  }>;
}

export interface WritingStats {
  level: string;
  submissions: number;
  revisions: number;
  words: number;
  average_words: number;
  first_band?: number;
  latest_band?: number;
  delta?: number;
  trend: string;
  criteria: Array<{ criterion: string; average_band: number; samples: number }>;
}

export interface WritingInsights {
  level: string;
  evaluated: number;
  recurring: Array<{
    category: string;
    items: Array<{ value: string; count: number }>;
  }>;
  disclaimer: string;
}

export interface PaperPartOutcome {
  part: number;
  name: string;
  status: "CREATED" | "SKIPPED" | "FAILED";
  exercise_id: string | null;
  reason: string | null;
}

export interface ListeningPaper {
  paper_id: string;
  title: string;
  level: string;
  theme: string | null;
  transcript_words: number;
  parts: PaperPartOutcome[];
  tasks: ListeningTask[];
  created: number;
  failed: number;
  skipped: number;
}

export interface PaperParts {
  level: string;
  generatable: ListeningPart[];
  skipped: PaperPartOutcome[];
  total_items: number;
}

export interface MockExamSectionPart {
  part: number;
  name: string;
  task_type: string;
  item_count: number;
  available: boolean;
  source: "existing" | "generate" | null;
  reason: string | null;
}

export interface MockExamSection {
  level: string;
  skill: string;
  name: string;
  duration_minutes: number;
  parts: MockExamSectionPart[];
  available_items: number;
  total_items: number;
  coverage: number;
  available: boolean;
  supported: boolean;
  reason?: string;
}

export interface MockExamItem {
  id: string;
  position: number;
  prompt: string;
  options: string[];
  max_score: number;
}

export interface MockExamBlock {
  part: number;
  name: string;
  exercise_id: string;
  title: string;
  instructions: string;
  context: string | null;
  exercise_type: string;
  part_audio: string | null;
  audio_mode: string;
  items: MockExamItem[];
}

export interface MockExamPlanEntry {
  part: number;
  name: string;
  exercise_id: string | null;
  item_count: number;
  task_type: string;
  skipped_reason: string | null;
}

export interface MockExamResultRow {
  item_id: string;
  part: number;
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

export interface MockExamReportPart {
  part: number;
  name: string;
  correct: number;
  total: number;
  score: number;
  max_score: number;
  percentage: number;
}

export interface MockExamReport {
  coverage?: number;
  available_items?: number;
  total_items?: number;
  skipped_parts?: Array<{ part: number; reason: string }>;
  parts?: MockExamReportPart[];
  weakest_part?: { part: number; name: string } | null;
  answers_given?: number;
  items_marked?: number;
  timed_out?: boolean;
  time_limit_seconds?: number;
  time_used_seconds?: number;
  scale_band?: [number, number] | null;
  disclaimer?: string;
}

export interface MockExam {
  id: string;
  level: string;
  skill: string;
  status: "IN_PROGRESS" | "SUBMITTED" | "EXPIRED";
  duration_seconds: number;
  official_duration_seconds: number;
  remaining_seconds: number;
  started_at: string | null;
  expires_at: string | null;
  submitted_at: string | null;
  plan: MockExamPlanEntry[];
  answers: Record<string, string>;
  score: number;
  max_score: number;
  percentage: number;
  scale_score: number | null;
  graded: boolean;
  report: MockExamReport;
  results: MockExamResultRow[];
  content?: MockExamBlock[];
}

export interface MockExamHistoryRow {
  id: string;
  level: string;
  skill: string;
  status: string;
  percentage: number;
  scale_score: number | null;
  score: number;
  max_score: number;
  submitted_at: string | null;
  timed_out: boolean;
  delta: number | null;
  previous_id: string | null;
  previous_percentage: number | null;
}

export interface MockExamHistory {
  mocks: MockExamHistoryRow[];
  count: number;
  best: { id: string; percentage: number; level: string; skill: string } | null;
}

export interface MockExamReadiness {
  level: string;
  label: "unknown" | "not_ready" | "borderline" | "likely_ready";
  score: number | null;
  confidence: string;
  mocks_used: number;
  practice_attempts?: number;
  mock_average?: number | null;
  practice_accuracy?: number | null;
  note: string;
}

export interface VocabularyWord {
  id: number;
  word: string;
  word_key: string;
  part_of_speech: string;
  guideword: string;
  level: string;
  topic: string | null;
  definition: string | null;
  example: string | null;
  /** "ai:<provider>/<model>" when a model wrote the meaning, null when imported. */
  definition_source: string | null;
  source: string;
  status: "new" | "learning" | "known";
  due_at: string | null;
  interval_days: number;
  reps: number;
  lapses: number;
  reviews: number;
  correct: number;
}

export interface VocabularySession {
  /** The levels the session was built from, exactly as requested. */
  levels: string[];
  cards: VocabularyWord[];
  due_count: number;
  new_count: number;
  total_available: number;
}

/** A structure the learner can practise, e.g. "Not only... but also" at C1. */
export interface RephrasingStructure {
  id: number;
  level: string;
  category: string;
  text: string;
  // Present in the picker payload; the list endpoint does not send it.
  last_practised_at?: string | null;
}

export interface RephrasingCategory {
  category: string;
  count: number;
}

export interface RephrasingLevel {
  level: string;
  total: number;
  categories: RephrasingCategory[];
}

export interface VocabularyLevelCount {
  level: string;
  count: number;
}

/** Two exercises exist per word; the hard one has plausible wrong options. */
export type VocabularyClozeDifficulty = "standard" | "hard";

/** A fill-the-gap exercise. The word is absent until it has been answered. */
export interface VocabularyCloze {
  entry_id: number;
  level: string;
  part_of_speech: string;
  topic: string | null;
  /**
   * Which exercise this is: `standard` can mostly be answered by eliminating
   * absurd options, `hard` needs the collocation or the shade of meaning.
   */
  difficulty: VocabularyClozeDifficulty;
  /** The sentence, with `gap` where the word was removed. */
  sentence: string;
  gap: string;
  options: string[];
  option_count: number;
  source: string;
  /** Present only in the graded response. */
  answer?: string;
  word?: string;
  definition?: string | null;
  example?: string | null;
  correct?: boolean;
  choice?: string;
  review?: VocabularyWord;
}

export interface VocabularyStats {
  levels: string[] | null;
  total_words: number;
  new: number;
  learning: number;
  known: number;
  due_now: number;
  reviews: number;
  accuracy: number | null;
  coverage: number;
}

export interface TranscriptionInfo {
  engine: string;
  model_size: string;
  device: string;
  compute_type: string;
  beam_size: number;
  loaded: boolean;
  enabled: boolean;
  worker: string;
  max_audio_bytes: number;
  min_transcript_words: number;
  languages: string[];
  pending_jobs: number;
}

export interface TranscriptionJob {
  id: string;
  status: "PENDING" | "RUNNING" | "READY" | "FAILED" | "CANCELLED";
  progress: number;
  attempts: number;
  audio_ref: string;
  original_name: string;
  size_bytes: number;
  language: string | null;
  requested_language: string | null;
  duration_seconds: number | null;
  model_size: string;
  device: string;
  transcript: string | null;
  word_count: number;
  segments: Array<{ start: number; end: number; text: string }>;
  edited: boolean;
  error: string | null;
  ready_for_generation: boolean;
  started_at: string | null;
  finished_at: string | null;
  created_at: string | null;
}

export interface ListeningPart {
  level: string;
  part: number;
  name: string;
  task_type: string;
  item_count: number;
  exercise_types: string[];
  instructions: string;
}

export interface ListeningTaskSummary {
  id: string;
  level: string;
  part: number;
  title: string;
  instructions: string;
  exercise_type: string;
  item_count: number;
  difficulty: number;
  audio_mode: string;
  audio_available: boolean;
  audio_ref: string | null;
  voice_hint: string | null;
  play_limit: number;
  plays_used: number;
  plays_left: number | null;
  playback_unlimited: boolean;
  attempted: boolean;
  custom: boolean;
}

export interface ListeningPlayback {
  audio_available: boolean;
  audio_mode: string;
  play_limit: number;
  plays_used: number;
  plays_left: number | null;
  unlimited: boolean;
  token: string | null;
  expires_in: number;
  enforced: boolean;
  practice: boolean;
}

export interface ListeningItem {
  id: string;
  position: number;
  item_type: string;
  prompt: string;
  options: string[];
  max_score: number;
}

export interface ListeningTask extends ListeningTaskSummary {
  topics: string[];
  items: ListeningItem[];
  transcript: string | null;
  script: string | null;
}

export interface SpeakingTask {
  id: string;
  level: string;
  part: number;
  task_type: string;
  title: string;
  instructions: string;
  prompts: string[];
  preparation_seconds: number;
  speaking_seconds: number;
  min_words: number;
  criteria: string[];
  topics: string[];
}

export interface SpeakingCriterion {
  criterion: string;
  band: number | null;
  label: string;
  comment: string;
  evidence: string[];
  measured: boolean;
}

export interface SpeakingSubmission {
  id: string;
  task_id: string;
  task_title: string;
  level: string;
  part: number;
  task_type: string;
  transcript: string;
  transcript_source: string;
  word_count: number;
  duration_seconds: number;
  has_audio: boolean;
  audio_bytes: number | null;
  created_at: string | null;
  evaluation: {
    criteria: SpeakingCriterion[];
    overall: {
      band: number;
      label: string;
      summary: string;
      weakest: string | null;
      improvements: string[];
      confidence: string;
      disclaimer: string;
    };
    statistics: {
      words: number;
      duration_seconds: number;
      words_per_minute: number;
      sentences: number;
      average_sentence_words: number;
      lexical_diversity: number;
      fillers: Record<string, number>;
      filler_total: number;
      filler_ratio: number;
      repeated_words: string[];
      discourse_markers: string[];
      complexity_markers: string[];
      tenses: string[];
      min_words: number;
      expected_seconds: number;
    };
    provider: string;
    model: string;
    criteria_version: string;
  } | null;
}

export interface SpeakingStats {
  level: string;
  submissions: number;
  recorded: number;
  first_band?: number;
  latest_band?: number;
  delta?: number;
  trend: string;
  average_wpm: number;
  criteria: Array<{ criterion: string; average_band: number; samples: number }>;
}

export interface Health {
  status: string;
  app: string;
  version: string;
  environment: string;
  llm_provider: string;
  llm_model: string;
  llm_ready: boolean;
  counts: { topics: number; exercises: number; attempts: number };
}

export interface Profile {
  id: number;
  username: string;
  display_name: string;
  avatar_color: string;
  preferred_level: string | null;
  /** "en" or "no": the language this profile is studying. */
  preferred_language: string;
  /** Band chosen per language, e.g. { en: "C1", no: "NO:B1" }. */
  level_by_language?: Record<string, string>;
  /** "light" | "dark" | "system". */
  theme: string;
  /** Accent colour name. */
  accent: string;
  target_exam: string | null;
  last_active_at: string | null;
  archived_at: string | null;
  attempts: number;
}

export interface StatsPeriod {
  from: string;
  to: string;
  granularity: string;
}

export interface StatsOverview {
  period: StatsPeriod;
  filters: {
    level: string | null;
    exercise_type: string | null;
    skill: string | null;
    difficulty: number | null;
  };
  attempts: number;
  correct: number;
  incorrect: number;
  accuracy: number;
  simple_accuracy: number;
  score: number;
  max_score: number;
  exercises: number;
  expected_accuracy: number;
  adjusted_accuracy: number;
  avg_difficulty: number;
  accuracy_last_7d: number | null;
  attempts_last_7d: number;
  accuracy_last_30d: number | null;
  attempts_last_30d: number;
  confidence: "ok" | "low";
  study_sessions: number;
  sessions_finished: number;
  completion_rate: number;
  active_days: number;
  streak: number;
  errors_open: number;
  errors_resolved: number;
  topics_practised: number;
  topics_available: number;
  coverage: number;
  average_mastery: number;
}

export interface TrendInfo {
  direction: "improving" | "declining" | "stable" | "insufficient_data";
  delta: number;
  first_half_accuracy: number;
  second_half_accuracy: number;
  first_half_attempts: number;
  second_half_attempts: number;
}

export interface ChangeInfo {
  absolute: number | null;
  relative: number | null;
  confidence: "ok" | "low";
}

export interface ExerciseTypeStats {
  exercise_type: string;
  attempts: number;
  correct: number;
  incorrect: number;
  accuracy: number;
  simple_accuracy: number;
  score: number;
  max_score: number;
  exercises: number;
  expected_accuracy: number;
  adjusted_accuracy: number;
  avg_difficulty: number;
  accuracy_last_7d: number | null;
  attempts_last_7d: number;
  accuracy_last_30d: number | null;
  attempts_last_30d: number;
  confidence: "ok" | "low";
  previous_accuracy: number | null;
  change: ChangeInfo;
  trend: TrendInfo;
}

export interface SkillStats {
  skill: string;
  attempts: number;
  correct: number;
  accuracy: number;
  simple_accuracy: number;
  exercises: number;
  adjusted_accuracy: number;
  confidence: "ok" | "low";
}

export interface TopicStats {
  topic_id: string;
  name: string;
  category: string;
  difficulty: number;
  attempts: number;
  correct: number;
  accuracy: number;
}

export interface EvolutionPoint {
  bucket: string;
  attempts: number;
  correct: number;
  accuracy: number;
  moving_average: number | null;
}

export interface Evolution {
  period: StatsPeriod;
  granularity: string;
  metrics: string[];
  points: EvolutionPoint[];
  total_attempts: number;
}

export interface ErrorStats {
  period: StatsPeriod;
  total: number;
  open: number;
  resolved: number;
  resolution_rate: number;
  by_category: Array<{ category: string; total: number; open: number; resolved: number }>;
  top_topics: Array<{ topic_id: string; name: string; errors: number }>;
}

export interface RetentionStats {
  period: StatsPeriod;
  first_attempts: number;
  first_accuracy: number;
  review_attempts: number;
  review_accuracy: number;
  reviews_due: number;
  total_lapses: number;
}

export interface CompareStats {
  period: StatsPeriod;
  previous_period: StatsPeriod;
  current: { attempts: number; accuracy: number; active_days: number; errors_open: number };
  previous: { attempts: number; accuracy: number; active_days: number; errors_open: number };
  accuracy_change: ChangeInfo;
  volume_change: number;
  by_exercise_type: Array<{
    exercise_type: string;
    current_accuracy: number;
    current_attempts: number;
    previous_accuracy: number | null;
    previous_attempts: number;
    change: ChangeInfo;
  }>;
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

/** One block of a lesson body. The renderer understands every `kind` here. */
export type LessonSection =
  | { kind: "paragraph"; title?: string; text: string }
  | { kind: "rule" | "examples"; title?: string; items: string[] }
  | { kind: "warning" | "tip"; title?: string; text: string }
  | { kind: "steps"; title?: string; steps: string[] }
  | { kind: "table"; title?: string; headers: string[]; rows: string[][] };

export interface LessonSummary {
  id: number;
  level: string;
  language: string;
  slug: string;
  title: string;
  summary: string;
  topic_id: string | null;
  task_type: string;
  difficulty: number;
  estimated_minutes: number;
  section_count: number;
}

export interface Lesson extends Omit<LessonSummary, "section_count"> {
  sections: LessonSection[];
  version?: string;
}

export interface LessonCoverage {
  level: string;
  topics: number;
  with_lesson: number;
  coverage: number;
  missing: string[];
}

// --- Guide-driven lessons --------------------------------------------------
//
// The lesson screen lists the imported grammar guide, not the hand-written
// lessons above. A block is the unit: it is what the guide teaches, what an
// explanation is generated for, and what practice is started from.

export interface GuideBlock {
  /** The block's name, as the guide writes it ("Present Continuous"). */
  topic: string;
  /** What the block covers, shown as a preview and used as the exercise focus. */
  subtopics: string[];
  /**
   * One-line summary. The Norwegian guides describe each block instead of
   * listing subtopics, so this is what the block shows and practises.
   */
  description?: string;
  slug: string;
  /** Level key of the block: "B1" for English, "NO:B1" for Norwegian. */
  level: string;
  /** Catalogue topic used for practice, when this block maps to one. */
  topic_id: string | null;
  /** ISO timestamp of the last submitted exercise from this block. */
  last_practised_at: string | null;
  /** True once the explanation has been generated (the cache is shared). */
  has_explanation: boolean;
}

export interface GuideCategory {
  name: string;
  blocks: GuideBlock[];
}

export interface GuideSection {
  level: string;
  categories: GuideCategory[];
}

export interface GuideListing {
  language: string;
  levels: string[];
  sections: GuideSection[];
  /** Level that was asked for. Empty sections with this set mean "no guide". */
  requested_level?: string | null;
}

export interface GuideExplanation {
  /** False until the text exists; the block is described either way. */
  generated: boolean;
  level: string;
  slug: string;
  topic: string;
  category: string;
  subtopics: string[];
  description?: string;
  topic_id: string | null;
  /**
   * Formats this block can be practised in, best first. Derived from the
   * catalogue topic when the block maps to one, and narrowed to what the
   * configured provider can actually generate, so every option works.
   */
  exercise_types?: string[];
  markdown: string | null;
  provider?: string;
  model?: string;
  prompt_version: string;
  created_at?: string | null;
}
