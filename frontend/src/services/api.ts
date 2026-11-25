import type {
  AttemptSummary,
  CompareStats,
  Coverage,
  Dashboard,
  ErrorRecord,
  ErrorStats,
  Evolution,
  ExamStructure,
  Exercise,
  ExerciseTypeStats,
  ExamOption,
  Health,
  GuideExplanation,
  GuideListing,
  Lesson,
  LessonCoverage,
  LessonSummary,
  Level,
  ListeningPart,
  ListeningPaper,
  ListeningPlayback,
  ListeningTask,
  ListeningTaskSummary,
  MockExam,
  MockExamHistory,
  MockExamReadiness,
  MockExamSection,
  Objectives,
  PaperParts,
  Profile,
  Recommendation,
  RephrasingLevel,
  RephrasingStructure,
  RetentionStats,
  SkillStats,
  SpeakingStats,
  SpeakingSubmission,
  SpeakingTask,
  StatsOverview,
  StudySession,
  SubmissionResult,
  TopicDetail,
  TopicProgressRow,
  TopicStats,
  TopicSummary,
  TranscriptionInfo,
  TranscriptionJob,
  VocabularyCloze,
  VocabularyClozeDifficulty,
  VocabularySession,
  VocabularyStats,
  VocabularyWord,
  WritingComparison,
  WritingInsights,
  WritingStats,
  WritingSubmission,
  WritingTask,
} from "../types";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export interface StatsQueryParams {  from?: string;
  to?: string;
  granularity?: string;
  level?: string;
  exercise_type?: string;
  skill?: string;
  difficulty?: number;
  [key: string]: string | number | boolean | undefined;
}

function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && String(value).length > 0) {
      search.set(key, String(value));
    }
  });
  const text = search.toString();
  return text ? `?${text}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!response.ok) {
    if (response.status === 401) {
      window.dispatchEvent(new CustomEvent("cambridge:unauthorized"));
    }
    const detail = (body as { detail?: unknown } | null)?.detail;
    let message = `Request failed (${response.status})`;
    if (typeof detail === "string") {
      message = detail;
    } else if (detail && typeof detail === "object" && "message" in detail) {
      message = String((detail as { message: unknown }).message);
    }
    throw new ApiError(message, response.status, detail);
  }
  return body as T;
}

/** Multipart upload: the browser sets the boundary, so no Content-Type here. */
async function upload<T>(path: string, form: FormData, method = "POST"): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    credentials: "include",
    body: form,
  });
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!response.ok) {
    if (response.status === 401) {
      window.dispatchEvent(new CustomEvent("cambridge:unauthorized"));
    }
    const detail = (body as { detail?: unknown } | null)?.detail;
    throw new ApiError(
      typeof detail === "string" ? detail : `Request failed (${response.status})`,
      response.status,
      detail,
    );
  }
  return body as T;
}

export const api = {
  health: () => request<Health>("/health"),
  // --- Profiles -----------------------------------------------------------
  profiles: (includeArchived = false) =>
    request<Profile[]>(`/profiles${query({ include_archived: includeArchived })}`),

  palette: () => request<{ colors: string[] }>("/profiles/palette"),

  me: () => request<{ profile: Profile | null }>("/profiles/me"),

  createProfile: (payload: {
    display_name: string;
    avatar_color?: string;
    preferred_level?: string;
  }) =>
    request<Profile>("/profiles", { method: "POST", body: JSON.stringify(payload) }),

  updateProfile: (
    profileId: number,
    payload: {
      display_name?: string;
      avatar_color?: string;
      preferred_level?: string;
      preferred_language?: string;
      theme?: string;
      accent?: string;
      target_exam?: string | null;
      archived?: boolean;
    },
  ) =>
    request<Profile>(`/profiles/${profileId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  selectProfile: (profileId: number) =>
    request<Profile>(`/profiles/${profileId}/select`, { method: "POST" }),

  clearProfile: () => request<null>("/profiles/clear", { method: "POST" }),

  deleteProfile: (profileId: number) =>
    request<null>(`/profiles/${profileId}`, { method: "DELETE" }),

  // --- Statistics ---------------------------------------------------------
  statsOverview: (params: StatsQueryParams = {}) =>
    request<StatsOverview>(`/stats/overview${query(params)}`),

  statsByExerciseType: (params: StatsQueryParams = {}) =>
    request<ExerciseTypeStats[]>(`/stats/by-exercise-type${query(params)}`),

  statsBySkill: (params: StatsQueryParams = {}) =>
    request<SkillStats[]>(`/stats/by-skill${query(params)}`),

  statsByTopic: (params: StatsQueryParams = {}) =>
    request<TopicStats[]>(`/stats/by-topic${query(params)}`),

  statsEvolution: (params: StatsQueryParams = {}) =>
    request<Evolution>(`/stats/evolution${query(params)}`),

  statsErrors: (params: StatsQueryParams = {}) =>
    request<ErrorStats>(`/stats/errors${query(params)}`),

  statsRetention: (params: StatsQueryParams = {}) =>
    request<RetentionStats>(`/stats/retention${query(params)}`),

  statsCompare: (params: StatsQueryParams = {}) =>
    request<CompareStats>(`/stats/compare${query(params)}`),

  // --- Writing ------------------------------------------------------------
  writingTasks: (params: { level?: string; part?: number } = {}) =>
    request<WritingTask[]>(`/writing/tasks${query(params)}`),

  submitWriting: (payload: {
    task_id: string;
    text: string;
    previous_id?: string | null;
    time_spent_seconds?: number;
  }) =>
    request<WritingSubmission>("/writing/submissions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  writingSubmissions: (params: { level?: string; task_id?: string; limit?: number } = {}) =>
    request<WritingSubmission[]>(`/writing/submissions${query(params)}`),

  writingSubmission: (submissionId: string) =>
    request<WritingSubmission>(`/writing/submissions/${submissionId}`),

  writingComparison: (submissionId: string) =>
    request<WritingComparison>(`/writing/submissions/${submissionId}/comparison`),

  writingStats: (level: string) => request<WritingStats>(`/writing/stats${query({ level })}`),

  writingInsights: (level: string) =>
    request<WritingInsights>(`/writing/insights${query({ level })}`),

  // --- Listening ----------------------------------------------------------
  listeningTasks: (level: string) =>
    request<ListeningTaskSummary[]>(`/listening/tasks${query({ level })}`),

  listeningParts: (level: string) =>
    request<ListeningPart[]>(`/listening/parts${query({ level })}`),

  createListeningTask: (form: FormData) => upload<ListeningTask>("/listening/custom", form),

  deleteListeningTask: (exerciseId: string) =>
    request<void>(`/listening/tasks/${exerciseId}`, { method: "DELETE" }),

  // --- Transcription queue (local faster-whisper) -------------------------

  transcriptionInfo: () => request<TranscriptionInfo>("/listening/transcription/info"),

  uploadTranscription: (form: FormData) =>
    upload<TranscriptionJob>("/listening/transcriptions", form),

  transcriptions: (limit = 20) =>
    request<TranscriptionJob[]>(`/listening/transcriptions${query({ limit })}`),

  transcription: (jobId: string) =>
    request<TranscriptionJob>(`/listening/transcriptions/${jobId}`),

  editTranscription: (jobId: string, transcript: string) => {
    const form = new FormData();
    form.set("transcript", transcript);
    return upload<TranscriptionJob>(`/listening/transcriptions/${jobId}`, form, "PATCH");
  },

  retryTranscription: (jobId: string) =>
    request<TranscriptionJob>(`/listening/transcriptions/${jobId}/retry`, { method: "POST" }),

  deleteTranscription: (jobId: string) =>
    request<void>(`/listening/transcriptions/${jobId}`, { method: "DELETE" }),

  generateFromTranscription: (jobId: string, form: FormData) =>
    upload<ListeningTask>(`/listening/transcriptions/${jobId}/generate`, form),

  // --- Papers (all parts at once) -----------------------------------------

  paperParts: (level: string) =>
    request<PaperParts>(`/listening/papers/parts${query({ level })}`),

  generatePaperFromTranscription: (jobId: string, form: FormData) =>
    upload<ListeningPaper>(`/listening/transcriptions/${jobId}/generate-paper`, form),

  generateAutoPaper: (form: FormData) => upload<ListeningPaper>("/listening/papers/auto", form),

  // --- Mock exams ---------------------------------------------------------

  mockSections: (level: string) =>
    request<MockExamSection[]>(`/mock-exams/sections${query({ level })}`),

  startMockExam: (level: string, skill: string) =>
    request<MockExam>("/mock-exams", {
      method: "POST",
      body: JSON.stringify({ level, skill }),
    }),

  mockExam: (id: string) => request<MockExam>(`/mock-exams/${id}`),

  saveMockAnswers: (id: string, answers: Record<string, string>) =>
    request<MockExam>(`/mock-exams/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ answers }),
    }),

  submitMockExam: (id: string, answers: Record<string, string>) =>
    request<MockExam>(`/mock-exams/${id}/submit`, {
      method: "POST",
      body: JSON.stringify({ answers }),
    }),

  mockExamHistory: () => request<MockExamHistory>("/mock-exams/history"),

  mockExamReadiness: (level: string) =>
    request<MockExamReadiness>(`/mock-exams/readiness${query({ level })}`),

  deleteMockExam: (id: string) => request<void>(`/mock-exams/${id}`, { method: "DELETE" }),

  // --- Vocabulary ---------------------------------------------------------

  vocabularySession: (levels: string[], limit?: number) =>
    request<VocabularySession>(
      `/vocabulary/session${query({ levels: levels.join(","), limit })}`,
    ),

  reviewWord: (entryId: number, result: "known" | "forgot" | "unsure") =>
    request<VocabularyWord>("/vocabulary/review", {
      method: "POST",
      body: JSON.stringify({ entry_id: entryId, result }),
    }),

  dismissWord: (entryId: number) =>
    request<VocabularyWord>(`/vocabulary/${entryId}/dismiss`, { method: "POST" }),

  defineWord: (entryId: number) =>
    request<VocabularyWord>(`/vocabulary/${entryId}/define`, { method: "POST" }),

  resetWord: (entryId: number) =>
    request<VocabularyWord>(`/vocabulary/${entryId}/state`, { method: "DELETE" }),

  vocabularyWords: (
    params: { level?: string; status?: string; topic?: string; q?: string; limit?: number; offset?: number } = {},
  ) => request<{ words: VocabularyWord[]; count: number; total: number }>(`/vocabulary/words${query(params)}`),

  vocabularyStats: (levels: string[]) =>
    request<VocabularyStats>(`/vocabulary/stats${query({ levels: levels.join(",") })}`),

  vocabularyTopics: () =>
    request<Array<{ topic: string; count: number }>>("/vocabulary/topics"),

  vocabularyLevelCounts: () =>
    request<Array<{ level: string; count: number }>>("/vocabulary/levels"),

  vocabularyCloze: (
    entryId: number,
    difficulty: VocabularyClozeDifficulty = "standard",
  ) =>
    request<VocabularyCloze>(`/vocabulary/${entryId}/cloze${query({ difficulty })}`),

  // Read-only: the adaptive session already chose the word and only needs the card.
  vocabularyEntry: (entryId: number) =>
    request<VocabularyWord>(`/vocabulary/${entryId}`),

  answerVocabularyCloze: (
    entryId: number,
    choice: string,
    difficulty: VocabularyClozeDifficulty = "standard",
  ) =>
    request<VocabularyCloze>(`/vocabulary/${entryId}/cloze/answer`, {
      method: "POST",
      body: JSON.stringify({ choice, difficulty }),
    }),

  resetVocabularyCloze: (
    entryId: number,
    difficulty: VocabularyClozeDifficulty = "standard",
  ) =>
    request<{ entry_id: number; difficulty: string; reset: boolean }>(
      `/vocabulary/${entryId}/cloze${query({ difficulty })}`,
      { method: "DELETE" },
    ),

  prefetchVocabularyClozes: (
    entryIds: number[],
    difficulty: VocabularyClozeDifficulty = "standard",
  ) =>
    request<{ queued: number }>("/vocabulary/cloze/prefetch", {
      method: "POST",
      body: JSON.stringify({ entry_ids: entryIds, difficulty }),
    }),

  listeningTask: (exerciseId: string) =>
    request<ListeningTask>(`/listening/tasks/${exerciseId}`),

  listeningPlay: (exerciseId: string, practice = false) =>
    request<ListeningPlayback>(
      `/listening/tasks/${exerciseId}/play${query({ practice })}`,
      { method: "POST" },
    ),

  /** Tokenised stream URL. The token is short-lived and bound to the profile. */
  listeningAudioUrl: (exerciseId: string, token: string) =>
    `/api/listening/tasks/${exerciseId}/audio${query({ token })}`,

  listeningTranscript: (exerciseId: string) =>
    request<{ exercise_id: string; transcript: string }>(
      `/listening/tasks/${exerciseId}/transcript`,
    ),

  // --- Speaking -----------------------------------------------------------
  speakingTasks: (level: string) =>
    request<SpeakingTask[]>(`/speaking/tasks${query({ level })}`),

  submitSpeaking: (payload: {
    task_id: string;
    transcript: string;
    duration_seconds: number;
    transcript_source: string;
    audio_consent: boolean;
    audio?: Blob | null;
  }) => {
    const form = new FormData();
    form.set("task_id", payload.task_id);
    form.set("transcript", payload.transcript);
    form.set("duration_seconds", String(payload.duration_seconds));
    form.set("transcript_source", payload.transcript_source);
    form.set("audio_consent", String(payload.audio_consent));
    if (payload.audio) {
      form.set("audio", payload.audio, "take.webm");
    }
    return upload<SpeakingSubmission>("/speaking/submissions", form);
  },

  speakingSubmissions: (level: string) =>
    request<SpeakingSubmission[]>(`/speaking/submissions${query({ level })}`),

  speakingSubmission: (submissionId: string) =>
    request<SpeakingSubmission>(`/speaking/submissions/${submissionId}`),

  deleteSpeakingSubmission: (submissionId: string) =>
    request<null>(`/speaking/submissions/${submissionId}`, { method: "DELETE" }),

  deleteSpeakingAudio: () =>
    request<{ removed: number; evaluations_kept: boolean }>("/speaking/audio", {
      method: "DELETE",
    }),

  speakingStats: (level: string) =>
    request<SpeakingStats>(`/speaking/stats${query({ level })}`),

  levels: () => request<Level[]>("/levels"),

  topics: (params: { level?: string; category?: string; q?: string } = {}) =>
    request<TopicSummary[]>(`/topics${query(params)}`),

  topic: (topicId: string) => request<TopicDetail>(`/topics/${encodeURIComponent(topicId)}`),

  categories: () =>
    request<{ categories: string[]; exercise_types: string[] }>("/catalog/categories"),

  objectives: (level: string) => request<Objectives>(`/catalog/objectives/${level}`),

  coverage: (level: string) => request<Coverage>(`/catalog/coverage/${level}`),

  exam: (level: string) => request<ExamStructure>(`/exams/${level}`),

  examOptions: () => request<ExamOption[]>("/exams/options"),

  importCatalog: () =>
    request<Record<string, unknown>>("/catalog/import", { method: "POST" }),

  generateExercise: (payload: {
    level: string;
    topic_id?: string;
    exercise_type?: string;
    difficulty?: number;
    part?: number;
  }) =>
    request<Exercise>("/exercises/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // --- Lessons ------------------------------------------------------------

  lessons: (params: { level?: string; topic_id?: string; task_type?: string; q?: string } = {}) =>
    request<LessonSummary[]>(`/lessons${query(params)}`),

  lesson: (lessonId: number) => request<Lesson>(`/lessons/${lessonId}`),

  /** The lesson behind a topic, or null when the topic has none. */
  lessonForTopic: (level: string, topicId: string) =>
    request<{ lesson: Lesson | null }>(
      `/lessons/for-topic${query({ level, topic_id: topicId })}`,
    ),

  lessonCoverage: (level: string) =>
    request<LessonCoverage>(`/lessons/coverage${query({ level })}`),

  // --- Guide-driven lessons ----------------------------------------------
  //
  // The imported grammar syllabus. These sit alongside the hand-written
  // lessons above: the catalogue answers "is there a lesson for this topic?",
  // the guide answers "what does the syllabus teach, in what order?".

  /** Categories and blocks for a language, in the guide's teaching order. */
  guideLessons: (params: { language?: string; level?: string } = {}) =>
    request<GuideListing>(`/lessons/guides${query(params)}`),

  /** One block's explanation; `generated` is false until it has been asked for. */
  guideBlock: (level: string, slug: string, language = "en") =>
    request<GuideExplanation>(
      `/lessons/guides/${encodeURIComponent(level)}/${encodeURIComponent(slug)}${query({ language })}`,
    ),

  /** Generate the explanation for a block, or return the cached one. */
  explainGuideBlock: (level: string, slug: string, language = "en", force = false) =>
    request<GuideExplanation>(
      `/lessons/guides/${encodeURIComponent(level)}/${encodeURIComponent(slug)}/explain${query({
        language,
        force: force ? "true" : undefined,
      })}`,
      { method: "POST" },
    ),

  /** Practice the block that was just read, including blocks with no topic. */
  guidePractice: (
    level: string,
    slug: string,
    language = "en",
    exerciseType?: string,
  ) =>
    request<Exercise>(
      `/lessons/guides/${encodeURIComponent(level)}/${encodeURIComponent(slug)}/practice${query({
        language,
      })}`,
      { method: "POST", body: JSON.stringify({ exercise_type: exerciseType ?? null }) },
    ),

  // --- Rephrasing ---------------------------------------------------------

  rephrasingCatalogue: () =>
    request<RephrasingLevel[]>("/rephrasing/catalogue"),

  rephrasingStructures: (params: {
    level: string;
    category?: string;
    q?: string;
  }) => request<RephrasingStructure[]>(`/rephrasing/structures${query(params)}`),

  rephrasingProgress: (level: string) =>
    request<Record<string, { exercises: number }>>(`/rephrasing/progress${query({ level })}`),

  generateRephrasing: (structureId: number, itemCount?: number) =>
    request<Exercise>("/rephrasing/generate", {
      method: "POST",
      body: JSON.stringify({ structure_id: structureId, item_count: itemCount }),
    }),

  // One item per structure, so the exercise does not teach the pattern by the
  // second item and stop testing anything.
  generateMixedRephrasing: (payload: {
    level: string;
    item_count?: number;
    category?: string;
    q?: string;
  }) =>
    request<Exercise>("/rephrasing/mixed", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  exercise: (exerciseId: string) => request<Exercise>(`/exercises/${exerciseId}`),

  submitAttempts: (
    exerciseId: string,
    answers: Array<{ item_id: string; answer: string }>,
    sessionId?: string | null,
  ) =>
    request<SubmissionResult>("/attempts", {
      method: "POST",
      body: JSON.stringify({
        exercise_id: exerciseId,
        answers,
        session_id: sessionId ?? null,
      }),
    }),

  attempts: (params: { level?: string; topic_id?: string; limit?: number } = {}) =>
    request<AttemptSummary[]>(`/attempts${query(params)}`),

  dashboard: (level: string) => request<Dashboard>(`/progress/summary${query({ level })}`),

  progressTopics: (level: string) =>
    request<TopicProgressRow[]>(`/progress/topics${query({ level })}`),

  recommendations: (level: string) =>
    request<Recommendation[]>(`/progress/recommendations${query({ level })}`),

  errors: (params: { level?: string; category?: string; resolved?: boolean } = {}) =>
    request<ErrorRecord[]>(`/errors${query(params)}`),

  resolveError: (errorId: number) =>
    request<{ id: number; resolved: boolean }>(`/errors/${errorId}/resolve`, {
      method: "POST",
    }),

  createSession: (payload: {
    mode: string;
    level?: string;
    target_exam?: string;
    meta?: Record<string, unknown>;
  }) =>
    request<StudySession>("/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createAdaptiveSession: (payload: { level?: string; size?: number }) =>
    request<StudySession>("/sessions/adaptive", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  finishSession: (sessionId: string) =>
    request<StudySession>(`/sessions/${sessionId}/finish`, { method: "POST" }),
};
