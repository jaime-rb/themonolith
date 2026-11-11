import type {
  AttemptSummary,
  Coverage,
  Dashboard,
  ErrorRecord,
  ExamStructure,
  Exercise,
  Health,
  Level,
  Objectives,
  Recommendation,
  StudySession,
  SubmissionResult,
  TopicDetail,
  TopicProgressRow,
  TopicSummary,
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

export const api = {
  health: () => request<Health>("/health"),

  levels: () => request<Level[]>("/levels"),

  topics: (params: { level?: string; category?: string; q?: string } = {}) =>
    request<TopicSummary[]>(`/topics${query(params)}`),

  topic: (topicId: string) => request<TopicDetail>(`/topics/${encodeURIComponent(topicId)}`),

  categories: () =>
    request<{ categories: string[]; exercise_types: string[] }>("/catalog/categories"),

  objectives: (level: string) => request<Objectives>(`/catalog/objectives/${level}`),

  coverage: (level: string) => request<Coverage>(`/catalog/coverage/${level}`),

  exam: (level: string) => request<ExamStructure>(`/exams/${level}`),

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

  finishSession: (sessionId: string) =>
    request<StudySession>(`/sessions/${sessionId}/finish`, { method: "POST" }),
};
