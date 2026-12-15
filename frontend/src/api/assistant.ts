import { http } from "@/utils/http";

type R<T = any> = { code: number; message: string; data: T };

export type ModelProvider = string;

export interface AiProviderPreset {
  value: string;
  label: string;
  group: string;
  base_url: string;
  key_required: boolean;
  note: string;
}

export interface AiModelConfig {
  id: number;
  name: string;
  provider: ModelProvider;
  provider_label: string;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_masked: string;
  temperature: number;
  max_tokens: number;
  timeout: number;
  extra_params: Record<string, any>;
  is_default: boolean;
  enabled: boolean;
  last_test_ok: boolean | null;
  last_test_latency_ms: number | null;
  last_test_at: string | null;
  last_test_error: string;
  remark: string;
  created_at: string;
  updated_at: string;
}

export interface AssistantSession {
  id: string;
  title: string;
  archived: boolean;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface AssistantConfirmPayload {
  action_id: string;
  title: string;
  details: Array<{ label: string; value: string }>;
  warnings: string[];
}

export interface AssistantMessage {
  id: string;
  role: "user" | "assistant" | "tool" | "system";
  content: {
    text?: string;
    confirm?: AssistantConfirmPayload;
    record?: Record<string, any>;
  };
  text: string;
  created_at: string;
}

const base = "/api/assistant";

export const assistantModels = {
  list: () => http.get<R<AiModelConfig[]>, any>(`${base}/models/`),
  providers: () =>
    http.get<R<AiProviderPreset[]>, any>(`${base}/models/providers/`),
  discover: (data: {
    provider?: string;
    base_url?: string;
    api_key?: string;
    config_id?: number;
  }) =>
    http.post<R<{ models: string[]; count: number }>, any>(
      `${base}/models/discover/`,
      { data }
    ),
  create: (data: Partial<AiModelConfig>) =>
    http.post<R<AiModelConfig>, any>(`${base}/models/`, { data }),
  update: (id: number, data: Partial<AiModelConfig>) =>
    http.request<R<AiModelConfig>>("patch", `${base}/models/${id}/`, { data }),
  remove: (id: number) => http.request<R>("delete", `${base}/models/${id}/`),
  test: (id: number) =>
    http.post<R<{ ok: boolean; latency_ms: number; model: string }>, any>(
      `${base}/models/${id}/test/`
    )
};

export const assistantSessions = {
  list: () => http.get<R<AssistantSession[]>, any>(`${base}/sessions/`),
  create: () => http.post<R<AssistantSession>, any>(`${base}/sessions/`, {}),
  messages: (id: string) =>
    http.get<R<AssistantMessage[]>, any>(`${base}/sessions/${id}/messages/`),
  remove: (id: string) => http.request<R>("delete", `${base}/sessions/${id}/`),
  health: () =>
    http.get<
      R<{ ok: boolean; model?: string; model_name?: string; message?: string }>,
      any
    >(`${base}/health/`)
};
