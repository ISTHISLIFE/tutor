export type Page =
  "home" | "library" | "progress" | "settings" | "workspace" | "results";
export type Route = { page: Page; id?: string };
export type LearningLevel = "not_learnt" | "learning" | "competent" | "mastered";
export type LearningRating = { value: LearningLevel; revision: number };
export type Question = {
  id: string;
  prompt: string;
  options: string[];
  concept: string;
  difficulty: string;
  dimension: string;
  hint_used?: boolean;
  solution_used?: boolean;
  hint?: string;
  correct?: number;
  explanation?: string;
  answer?: {
    option: number;
    correct: boolean;
    assisted: boolean;
    timestamp: string;
  };
};
export type ResultQuestion = Question & {
  selected: number;
  is_correct: boolean;
  weight: number;
};
export type Result = {
  id: string;
  score: number;
  classification: string;
  confidence: string;
  confidence_note: string;
  questions: ResultQuestion[];
  strengths: string[];
  weaknesses: string[];
  completed_at: string;
  duration_seconds: number;
  studied_seconds: number;
};
export type SessionSummary = {
  id: string;
  topic: string;
  category: string;
  description: string;
  icon: string;
  color: string;
  source: string;
  sample: boolean;
  created_at: string;
  updated_at: string;
  difficulty: string;
  studied_seconds: number;
  answered: number;
  correct: number;
  assessments: Result[];
  active_assessment: boolean | ActiveAssessment | null;
  objectives: string[];
  assisted: number;
  progress: LearningRating;
};
export type ActiveAssessment = {
  id: string;
  started_at: string;
  questions: Question[];
  answers: Record<string, number>;
};
export type Session = Omit<SessionSummary, "active_assessment"> & {
  scope: string;
  prerequisites: string[];
  sections: { id: string; title: string; content: string }[];
  questions: Question[];
  messages: { id: string; role: string; content: string; timestamp: string }[];
  active_assessment: ActiveAssessment | null;
  remaining_sample_questions: number;
  integration: { task_id: string; knowledge_node_id?: string } | null;
};
export type Status = {
  provider_connected: boolean;
  model: string | null;
  mode: string;
  version: string;
};
export type ProviderConfig = {
  protocol: "chat" | "responses";
  read_only?: boolean;
  provider: "openai" | "openrouter" | "ollama" | "custom";
  api_base: string;
  model: string;
  has_api_key: boolean;
  local_provider: boolean;
  enabled: boolean;
  configured: boolean;
  source: string;
};

let accountId: string | null = null;
let refreshPromise: Promise<boolean> | null = null;
export function setAccountId(id: string | null) { accountId = id; }
async function refreshAccount() {
  const response = await fetch("/api/auth/session", {method:"POST", headers: {"Content-Type":"application/json", ...(accountId ? {"X-Tutor-Account":accountId} : {})}});
  return response.ok;
}

export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      headers: { "Content-Type": "application/json", ...(accountId ? {"X-Tutor-Account":accountId} : {}) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
  } catch {
    throw new Error(
      "Cannot reach the server. Check that it is running and try again.",
    );
  }
  if (response.status === 401 && !path.startsWith("/auth/change")) {
    if (!refreshPromise) refreshPromise = refreshAccount().finally(() => { refreshPromise = null; });
    if (await refreshPromise) {
      response = await fetch(`/api${path}`, {method, signal, headers: {"Content-Type":"application/json", ...(accountId ? {"X-Tutor-Account":accountId} : {})}, ...(body === undefined ? {} : {body:JSON.stringify(body)})});
    }
    if (response.status === 401 && accountId) window.dispatchEvent(new Event("tutor-sign-in-required"));
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : `Something went wrong (${response.status}). Please try again.`,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export function duration(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  return minutes >= 60
    ? `${Math.floor(minutes / 60)}h ${minutes % 60}m`
    : `${minutes} min`;
}

export function dateLabel(date: string) {
  return new Date(date).toLocaleDateString("en-AU", {
    day: "numeric",
    month: "short",
  });
}
