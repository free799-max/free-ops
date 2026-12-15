import { ref } from "vue";
import { taskProjects } from "@/api/task";

/** 项目下拉选项：模块内共享缓存，避免每个页面重复请求 */
export const taskProjectOptions = ref<Array<{ label: string; value: number }>>(
  []
);

let loading: Promise<void> | null = null;

export function loadTaskProjectOptions(force = false): Promise<void> {
  if (loading && !force) return loading;
  loading = taskProjects
    .list({ page_size: 500, ordering: "name" })
    .then(r => {
      taskProjectOptions.value = (r.data?.list || []).map(p => ({
        label: p.name,
        value: p.id
      }));
    })
    .catch(() => {
      taskProjectOptions.value = [];
    })
    .finally(() => {
      loading = null;
    });
  return loading;
}
