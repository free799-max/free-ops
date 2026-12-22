<script setup lang="ts">
import { platforms } from "./platforms";
import Tencent from "~icons/ri/cloud-line";
import Account from "~icons/ri/user-3-line";
import Location from "~icons/ri/map-pin-line";
import Key from "~icons/ri/key-2-line";
import Network from "~icons/ri/node-tree";
import Edit from "~icons/ri/edit-line";
import Delete from "~icons/ri/delete-bin-line";
import Test from "~icons/ri/links-line";
import { useConfirm } from "@/utils/confirm";
import Sync from "~icons/ri/refresh-line";
import type { Source } from "@/api/cmdbSync";
import { categories, categoryOf } from "./filters";

defineProps<{
  providers: Record<string, string>;
  sources: Source[];
  filtered: boolean;
  working: boolean;
}>();
const emit = defineEmits<{
  edit: [source: Source];
  start: [source: Source];
  test: [id: number];
  remove: [id: number];
}>();
const confirm = useConfirm();
const categoryLabels = Object.fromEntries(
  categories.map(c => [c.value, c.label])
);
const accountLabels: Record<string, string> = {
  netbox: "站点",
  inventory: "机房",
  openstack: "项目",
  huawei: "项目"
};
function regionList(region: string) {
  return region
    .split(",")
    .map(r => r.trim())
    .filter(Boolean);
}
function regionDisplay(region: string) {
  const list = regionList(region);
  if (!list.length) return "—";
  return list.length > 1 ? `${list[0]} 等 ${list.length} 个` : list[0];
}
function remove(source: Source) {
  confirm({
    title: "删除数据源",
    content: "确认删除数据源「" + source.name + "」？",
    positiveText: "删除",
    onConfirm: () => emit("remove", source.id)
  });
}
</script>

<template>
  <n-empty
    v-if="!sources.length"
    class="empty"
    :description="
      filtered
        ? '没有符合查询条件的数据源'
        : '暂无数据源，点击右上角「新建数据源」开始配置'
    "
  />
  <div v-else class="source-grid">
    <article
      v-for="source in sources"
      :key="source.id"
      :aria-label="source.name"
      :style="{
        '--brand': platforms[source.provider]?.color || 'var(--primary)'
      }"
    >
      <header>
        <svg class="waves" viewBox="0 0 180 84" fill="none" aria-hidden="true">
          <path
            v-for="i in 10"
            :key="i"
            :d="`M0 ${84 + i * 3} C68 ${70 - i * 5}, 98 ${120 - i * 2}, 184 ${12 + i * 5}`"
          />
        </svg>
        <div class="logo">
          <component
            :is="platforms[source.provider]?.icon || Tencent"
            aria-hidden="true"
          />
        </div>
        <div class="identity">
          <h3 :title="source.name">{{ source.name }}</h3>
          <div class="provider">
            {{ providers[source.provider] || source.provider }}
            <span>·</span>
            {{ categoryLabels[categoryOf(source.provider)] }}
          </div>
        </div>
        <span
          class="sync-status"
          :class="{ enabled: source.enabled && source.template_enabled }"
          role="img"
          :title="
            '同步' +
            (source.enabled && source.template_enabled ? '已开启' : '已停用')
          "
          :aria-label="
            '同步' +
            (source.enabled && source.template_enabled ? '已开启' : '已停用')
          "
        >
          <Sync aria-hidden="true" />
        </span>
      </header>

      <dl>
        <dt>
          <Account aria-hidden="true" />{{
            accountLabels[source.provider] || "账号"
          }}
        </dt>
        <dd :title="source.account">{{ source.account || "—" }}</dd>
        <dt>
          <Location aria-hidden="true" />{{
            categoryOf(source.provider) === "physical" ? "网络域" : "地域"
          }}
        </dt>
        <dd :title="regionList(source.region).join('、')">
          {{ regionDisplay(source.region) }}
        </dd>
        <template v-if="source.provider !== 'inventory'">
          <dt><Key aria-hidden="true" />凭证</dt>
          <dd :title="source.secret_name">
            {{ source.secret_name || "未绑定" }}
          </dd>
        </template>
        <template v-if="source.networks.length">
          <dt><Network aria-hidden="true" />授权网段</dt>
          <dd :title="source.networks.join('、')">
            {{ source.networks.join("、") }}
          </dd>
        </template>
      </dl>

      <footer>
        <button
          type="button"
          :disabled="!source.enabled || !source.template_enabled || working"
          :title="
            !source.enabled
              ? '请先在编辑中启用同步'
              : !source.template_enabled
                ? '请先启用内部任务模板'
                : undefined
          "
          @click="emit('start', source)"
        >
          <Sync aria-hidden="true" />{{
            source.provider === "inventory" ? "导入清单" : "同步"
          }}
        </button>
        <button
          v-if="source.provider !== 'inventory'"
          type="button"
          :disabled="!source.secret || working"
          :aria-label="'检测' + source.name"
          @click="emit('test', source.id)"
        >
          <Test aria-hidden="true" />检测
        </button>
        <button
          type="button"
          :aria-label="'编辑' + source.name"
          @click="emit('edit', source)"
        >
          <Edit aria-hidden="true" />编辑
        </button>
        <button
          type="button"
          class="remove"
          :disabled="working"
          :aria-label="'删除' + source.name"
          @click="remove(source)"
        >
          <Delete aria-hidden="true" />删除
        </button>
      </footer>
    </article>
  </div>
</template>

<style scoped>
.empty {
  padding: 80px 0;
}

.source-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 310px), 1fr));
  gap: var(--db-gap-card);
  padding-block: 6px 8px;
}

article {
  display: flex;
  flex-direction: column;
  min-width: 0;
  container-type: inline-size;
  overflow: hidden;
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: var(--db-radius-inner);
  box-shadow: 0 2px 6px rgb(15 23 42 / 4%);
  transition: box-shadow 0.2s;
}

article:hover,
article:focus-within {
  box-shadow: var(--db-shadow-hover);
}

header {
  position: relative;
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 18px;
  overflow: hidden;
  background: linear-gradient(
    105deg,
    color-mix(in srgb, var(--brand) 10%, transparent),
    color-mix(in srgb, var(--brand) 3%, transparent)
  );
  isolation: isolate;
}

.waves {
  position: absolute;
  right: 0;
  bottom: 0;
  z-index: -1;
  height: 100%;
  pointer-events: none;
  mask-image: linear-gradient(to right, transparent, black 90%);
  stroke: var(--brand);
  stroke-opacity: 0.16;
}

.logo {
  display: grid;
  flex: none;
  place-items: center;
  width: 46px;
  height: 46px;
  color: var(--brand);
  background: var(--bg-card);
  border: 1px solid color-mix(in srgb, var(--brand) 14%, transparent);
  border-radius: 12px;
  box-shadow: 0 2px 5px rgb(15 23 42 / 5%);
}

footer svg,
dt svg {
  width: 15px;
  height: 15px;
}

footer svg {
  display: block;
  flex: none;
}

dt svg {
  color: var(--db-text-muted);
}

.logo svg {
  width: 28px;
  height: 28px;
}

.identity {
  flex: 1;
  min-width: 0;
}

h3,
.provider,
dd {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

h3 {
  font-size: 16px;
  font-weight: 600;
  line-height: 23px;
  color: var(--text-primary);
}

.provider {
  margin-top: 4px;
  font-size: 12px;
  line-height: 18px;
  color: var(--db-text-secondary);
}

.provider span {
  margin-inline: 3px;
}

.sync-status {
  display: grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 24px;
  font-size: 18px;
  color: var(--db-text-muted);
  opacity: 0.75;
}

.sync-status.enabled {
  color: var(--db-success-strong);
  opacity: 1;
}

.sync-status svg {
  display: block;
}

dl {
  display: grid;
  grid-template-columns: 84px minmax(0, 1fr);
  gap: 10px 12px;
  padding: 16px 18px;
  font-size: 13px;
  line-height: 20px;
  color: var(--db-text-body);
}

dt {
  display: flex;
  gap: 8px;
  align-items: center;
  color: var(--text-secondary);
}

footer {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  background: var(--db-bg-surface);
  border-top: 1px solid var(--db-border-light);
}

button {
  position: relative;
  display: flex;
  gap: 5px;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 0 4px;
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  color: var(--db-text-body);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  transition:
    color 0.15s,
    background-color 0.15s;
}

button + button::before {
  position: absolute;
  left: 0;
  width: 1px;
  height: 16px;
  content: "";
  background: var(--db-border);
}

button:focus-visible {
  outline: 2px solid currentcolor;
  outline-offset: -2px;
}

button:disabled {
  color: var(--text-muted);
  cursor: not-allowed;
}

button:is(:hover, :focus-visible):enabled {
  color: var(--primary);
  background: var(--primary-light);
}

.remove:is(:hover, :focus-visible):enabled {
  color: var(--db-error);
  background: var(--db-error-soft);
}

@container (width < 310px) {
  footer svg {
    display: none;
  }

  header,
  dl {
    padding-inline: 10px;
  }

  header {
    gap: 8px;
  }

  .logo {
    width: 38px;
    height: 38px;
  }

  footer button {
    gap: 4px;
  }
}
</style>
