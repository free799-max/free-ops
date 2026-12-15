import { computed, ref } from "vue";
import { getToken, setToken } from "@/utils/auth";
import { refreshTokenApi } from "@/api/user";
import { message as toast } from "@/utils/message";
import {
  assistantSessions,
  type AssistantConfirmPayload,
  type AssistantMessage,
  type AssistantSession
} from "@/api/assistant";

export interface ChatToolStep {
  call_id: string;
  name: string;
  title: string;
  args_summary?: string;
  ok?: boolean;
  summary?: string;
  status: "running" | "done";
}

export interface ChatItem {
  id: string;
  role: "user" | "assistant";
  text: string;
  tools: ChatToolStep[];
  confirm?: AssistantConfirmPayload & { status?: string };
  error?: string;
  streaming?: boolean;
}

function authHeader() {
  const token = getToken();
  return token?.accessToken ? `Bearer ${token.accessToken}` : "";
}

async function refreshToken() {
  const token = getToken();
  if (!token?.refreshToken) return false;
  try {
    const res = await refreshTokenApi({ refreshToken: token.refreshToken });
    if (res.success && res.data?.accessToken) {
      setToken(res.data as any);
      return true;
    }
  } catch {
    /* 忽略，交给上层提示 */
  }
  return false;
}

function parseSseBlock(block: string) {
  const dataLines: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }
  if (!dataLines.length) return null;
  try {
    return JSON.parse(dataLines.join("\n"));
  } catch {
    return null;
  }
}

export function useAgentChat() {
  const sessions = ref<AssistantSession[]>([]);
  const currentId = ref("");
  const items = ref<ChatItem[]>([]);
  const busy = ref(false);
  const modelHint = ref("");
  let controller: AbortController | null = null;

  const currentSession = computed(() =>
    sessions.value.find(item => item.id === currentId.value)
  );

  async function loadSessions() {
    const res = await assistantSessions.list();
    sessions.value = res.data || [];
    if (!currentId.value && sessions.value.length) {
      await switchSession(sessions.value[0].id);
    }
  }

  async function createSession() {
    const res = await assistantSessions.create();
    const session = res.data;
    sessions.value = [session, ...sessions.value];
    currentId.value = session.id;
    items.value = [];
    return session;
  }

  async function switchSession(id: string) {
    if (busy.value) stop();
    currentId.value = id;
    const res = await assistantSessions.messages(id);
    items.value = (res.data || [])
      .filter(row => row.role === "user" || row.role === "assistant")
      .map(mapHistory)
      .filter(item => item.text || item.confirm);
  }

  function mapHistory(row: AssistantMessage): ChatItem {
    return {
      id: row.id,
      role: row.role as "user" | "assistant",
      text: row.content?.text || row.text || "",
      tools: [],
      confirm: row.content?.confirm
    };
  }

  async function removeSession(id: string) {
    await assistantSessions.remove(id);
    sessions.value = sessions.value.filter(item => item.id !== id);
    if (currentId.value === id) {
      currentId.value = "";
      items.value = [];
      await loadSessions();
    }
  }

  function stop() {
    controller?.abort();
    controller = null;
    busy.value = false;
  }

  function pushAssistant(): ChatItem {
    const item: ChatItem = {
      id: `tmp-${Date.now()}`,
      role: "assistant",
      text: "",
      tools: [],
      streaming: true
    };
    items.value.push(item);
    return items.value[items.value.length - 1];
  }

  async function streamRequest(
    url: string,
    body: any,
    onEvent: (event: any) => void,
    retried = false
  ) {
    controller = new AbortController();
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: authHeader()
      },
      body: JSON.stringify(body),
      signal: controller.signal
    });
    if (res.status === 401 && !retried) {
      if (await refreshToken()) {
        return streamRequest(url, body, onEvent, true);
      }
      throw new Error("登录已过期，请重新登录");
    }
    if (!res.ok || !res.body) {
      const payload = await res.json().catch(() => null);
      throw new Error(payload?.message || `请求失败（HTTP ${res.status}）`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index = buffer.indexOf("\n\n");
      while (index >= 0) {
        const block = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const event = parseSseBlock(block);
        if (event) onEvent(event);
        index = buffer.indexOf("\n\n");
      }
    }
  }

  function handleEvent(item: ChatItem, event: any, onDone?: () => void) {
    switch (event.type) {
      case "meta":
        if (event.message_id) item.id = event.message_id;
        break;
      case "delta":
        item.text += event.text || "";
        break;
      case "tool": {
        item.tools.push({
          call_id: event.call_id,
          name: event.name,
          title: event.title,
          args_summary: event.args_summary,
          status: "running"
        });
        break;
      }
      case "tool_result": {
        const step = item.tools.find(tool => tool.call_id === event.call_id);
        if (step) {
          step.ok = event.ok;
          step.summary = event.summary;
          step.status = "done";
        }
        break;
      }
      case "confirm":
        item.confirm = {
          action_id: event.action_id,
          title: event.title,
          details: event.details || [],
          warnings: event.warnings || [],
          status: "pending"
        };
        break;
      case "done":
        item.streaming = false;
        onDone?.();
        break;
      case "error":
        item.error = event.message || "生成失败";
        item.streaming = false;
        onDone?.();
        break;
    }
  }

  async function send(text: string) {
    const content = text.trim();
    if (!content || busy.value) return;
    if (!currentId.value) {
      await createSession();
    }
    busy.value = true;
    items.value.push({
      id: `user-${Date.now()}`,
      role: "user",
      text: content,
      tools: []
    });
    const item = pushAssistant();
    try {
      await streamRequest(
        `/api/assistant/sessions/${currentId.value}/chat/`,
        { message: content },
        event => handleEvent(item, event, refreshQuietly)
      );
    } catch (error: any) {
      if (error?.name === "AbortError") {
        item.streaming = false;
      } else {
        item.error = error?.message || "请求失败";
        item.streaming = false;
        toast(item.error, { type: "error" });
      }
    } finally {
      busy.value = false;
      item.streaming = false;
    }
  }

  async function refreshQuietly() {
    try {
      const res = await assistantSessions.list();
      sessions.value = res.data || [];
    } catch {
      /* 列表刷新失败不影响对话 */
    }
  }

  async function confirm(actionId: string, decision: "confirm" | "cancel") {
    if (busy.value) return;
    const source = items.value.find(
      item => item.confirm?.action_id === actionId
    );
    if (source?.confirm) source.confirm.status = decision;
    busy.value = true;
    const item = pushAssistant();
    try {
      await streamRequest(
        `/api/assistant/actions/${actionId}/confirm/`,
        { decision },
        event => handleEvent(item, event, refreshQuietly)
      );
    } catch (error: any) {
      item.error = error?.message || "操作失败";
      item.streaming = false;
      toast(item.error, { type: "error" });
    } finally {
      busy.value = false;
      item.streaming = false;
    }
  }

  async function checkModel() {
    try {
      const res = await assistantSessions.health();
      modelHint.value = res.data?.ok
        ? `${res.data.model_name || ""} · ${res.data.model || ""}`
        : "未配置模型";
      return res.data?.ok;
    } catch {
      modelHint.value = "未配置模型";
      return false;
    }
  }

  return {
    sessions,
    currentId,
    currentSession,
    items,
    busy,
    modelHint,
    loadSessions,
    createSession,
    switchSession,
    removeSession,
    send,
    confirm,
    stop,
    checkModel
  };
}
