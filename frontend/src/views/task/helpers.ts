import dayjs from "dayjs";
import type { TaskEngine } from "@/api/task";

export function formatTime(value: string | null | undefined) {
  return value ? dayjs(value).format("YYYY-MM-DD HH:mm:ss") : "-";
}

/** 执行耗时：未开始显示 -，未结束显示进行中 */
export function formatDuration(
  startedAt: string | null,
  finishedAt: string | null
) {
  if (!startedAt) return "-";
  const end = finishedAt ? dayjs(finishedAt) : dayjs();
  const seconds = Math.max(0, end.diff(dayjs(startedAt), "second"));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes < 60) return `${minutes}m${rest ? `${rest}s` : ""}`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h${minutes % 60}m`;
}

export function formatSize(size: number) {
  if (!size) return "0 B";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

const ENTRYPOINT_LABELS: Partial<Record<TaskEngine, string>> = {
  ansible: "Playbook 路径",
  terraform: "Terraform 目录"
};

const ENTRYPOINT_PLACEHOLDERS: Partial<Record<TaskEngine, string>> = {
  ansible: "如 playbooks/deploy.yml",
  terraform: "如 environments/prod"
};

export function entrypointLabel(engine: TaskEngine) {
  return ENTRYPOINT_LABELS[engine] || "入口";
}

export function entrypointPlaceholder(engine: TaskEngine) {
  return ENTRYPOINT_PLACEHOLDERS[engine] || "";
}

/** 执行状态是否仍需轮询日志 */
export function isRunActive(status: string) {
  return ["queued", "preparing", "running"].includes(status);
}
