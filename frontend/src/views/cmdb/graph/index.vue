<script setup lang="ts">
import {
  computed,
  nextTick,
  onActivated,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from "vue";
import ServiceTreeManager from "./ServiceTreeManager.vue";
import { useServiceTrees } from "@/store/modules/serviceTrees";
import TreeIcon from "~icons/ri/node-tree";
import { useRouter } from "vue-router";
import * as echarts from "echarts/core";
import { GraphChart } from "echarts/charts";
import { TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { IconifyIconOnline } from "@/components/ReIcon";
import { message } from "@/utils/message";
import {
  CARDINALITY_LABELS,
  CARDINALITY_SHORT,
  getModels,
  getRelationBindings,
  type AssetModel,
  type ModelRelationBinding
} from "@/api/cmdb";
import { modelIconColor, modelNodeSvgUri } from "../models/modelIcons";

echarts.use([GraphChart, TooltipComponent, CanvasRenderer]);

defineOptions({ name: "CmdbGraph" });

const router = useRouter();
const serviceTrees = useServiceTrees();
const editing = ref<{ root?: number; edge?: number } | null>(null);

function openEditor(root?: number, edge?: number) {
  editing.value = { root, edge };
}

async function closeEditor() {
  editing.value = null;
  await nextTick();
  chart?.resize();
}

const selectedEdge = ref<number>();

const loading = ref(false);
const models = ref<AssetModel[]>([]);
const bindings = ref<ModelRelationBinding[]>([]);
const layout = ref<"force" | "circular">("force");
const enabledRelations = ref<string[]>([]);
const selectedId = ref<number | null>(null);

const chartRef = ref<HTMLDivElement>();
let chart: echarts.ECharts | null = null;

/** 关系类型未配置颜色时的兜底调色板 */
const REL_PALETTE = [
  "#f97316",
  "#0ea5e9",
  "#8b5cf6",
  "#10b981",
  "#ec4899",
  "#f59e0b",
  "#6366f1",
  "#14b8a6"
];

/** 图谱中出现过的关系类型（图例 + 过滤器），空颜色按调色板兜底 */
const relationTypes = computed(() => {
  const map = new Map<
    string,
    { code: string; name: string; color: string; count: number }
  >();
  bindings.value.forEach(b => {
    const item = map.get(b.relation_code) ?? {
      code: b.relation_code,
      name: b.relation_name,
      color: "",
      count: 0
    };
    if (!item.color && b.color) item.color = b.color;
    item.count += 1;
    map.set(b.relation_code, item);
  });
  return [...map.values()].map((t, i) => ({
    ...t,
    color: t.color || REL_PALETTE[i % REL_PALETTE.length]
  }));
});

/** 某关系类型的展示颜色（与图例一致） */
function relationColor(code: string) {
  return relationTypes.value.find(t => t.code === code)?.color ?? "#94a3b8";
}

const visibleBindings = computed(() =>
  bindings.value.filter(b => enabledRelations.value.includes(b.relation_code))
);

const selectedModel = computed(
  () => models.value.find(m => m.id === selectedId.value) ?? null
);

/** 选中模型的关联（区分出向 / 入向） */
const selectedBindings = computed(() => {
  if (!selectedId.value) return [];
  return bindings.value
    .filter(
      b =>
        b.source_model === selectedId.value ||
        b.target_model === selectedId.value
    )
    .map(b => ({
      ...b,
      outbound: b.source_model === selectedId.value
    }));
});

function buildOption() {
  const links = visibleBindings.value;
  const maxCount = Math.max(1, ...models.value.map(m => m.instance_count));
  const nodes = models.value.map(m => {
    const size = 46 + Math.round(18 * Math.sqrt(m.instance_count / maxCount));
    return {
      id: String(m.id),
      name: m.name,
      symbol: `image://${modelNodeSvgUri(m.icon, m.name)}`,
      symbolSize: size,
      label: {
        show: true,
        position: "bottom",
        distance: 8,
        formatter: `{a|${m.name}}\n{b|${m.instance_count} 实例}`,
        rich: {
          a: {
            fontSize: 13,
            color: "#1e293b",
            fontWeight: 600,
            padding: [3, 0]
          },
          b: { fontSize: 10, color: "#94a3b8" }
        }
      },
      model: m
    };
  });

  // 同一对模型间的多条边按序号正负错开弧度，自环用大弧度
  const pairCount = new Map<string, number>();
  const edges = links.map(b => {
    const self = b.source_model === b.target_model;
    const key = [b.source_model, b.target_model].sort().join("-");
    const idx = pairCount.get(key) ?? 0;
    pairCount.set(key, idx + 1);
    const curveness = self
      ? 0.6
      : idx === 0
        ? 0
        : (idx % 2 === 0 ? 1 : -1) * 0.12 * Math.ceil(idx / 2);
    const color = relationColor(b.relation_code);
    return {
      source: String(b.source_model),
      target: String(b.target_model),
      symbol: b.relation_is_symmetric ? ["none", "none"] : ["none", "arrow"],
      symbolSize: 10,
      lineStyle: {
        color,
        width: 1.6,
        curveness,
        opacity: 0.85
      },
      label: {
        show: true,
        fontSize: 11,
        color,
        backgroundColor: "#fff",
        borderColor: color,
        borderWidth: 1,
        borderRadius: 10,
        padding: [2, 7],
        opacity: 0.95,
        formatter: `${b.relation_name} ${CARDINALITY_SHORT[b.cardinality]}`
      },
      emphasis: {
        lineStyle: { width: 3, opacity: 1 },
        label: { fontSize: 12, fontWeight: 600 }
      },
      binding: b
    };
  });

  return {
    tooltip: {
      formatter: (p: any) => {
        if (p.dataType === "node") {
          const m = (p.data as any).model as AssetModel;
          return [
            `<b>${m.name}</b>（${m.code}）`,
            m.group_name ? `分组：${m.group_name}` : "",
            `实例数：${m.instance_count}`
          ]
            .filter(Boolean)
            .join("<br/>");
        }
        const b = (p.data as any).binding as ModelRelationBinding;
        const arrow = b.relation_is_symmetric ? "—" : "→";
        return `<b>${b.relation_name}</b>（${CARDINALITY_LABELS[b.cardinality]}）<br/>${b.source_model_name} ${arrow} ${b.target_model_name}`;
      }
    },
    series: [
      {
        type: "graph",
        layout: layout.value,
        roam: true,
        draggable: true,
        data: nodes,
        links: edges,
        circular: { rotateLabel: false },
        force: {
          repulsion: 900,
          edgeLength: [160, 280],
          gravity: 0.05,
          friction: 0.15
        },
        emphasis: {
          focus: "adjacency"
        },
        scaleLimit: { min: 0.3, max: 3 },
        animationDuration: 600
      }
    ]
  };
}

function render() {
  if (!chart) return;
  chart.setOption(buildOption(), true);
}

async function load() {
  loading.value = true;
  try {
    const [mRes, bRes] = await Promise.all([
      getModels(),
      getRelationBindings()
    ]);
    models.value = mRes.data ?? [];
    bindings.value = bRes.data ?? [];
    enabledRelations.value = relationTypes.value.map(t => t.code);
    await nextTick();
    render();
  } catch {
    message("加载关系图谱失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function toggleRelation(code: string) {
  const i = enabledRelations.value.indexOf(code);
  if (i >= 0) enabledRelations.value.splice(i, 1);
  else enabledRelations.value.push(code);
}

function goModelConfig() {
  router.push("/cmdb/models");
}

function onChartClick(params: any) {
  if (params.dataType === "node") {
    selectedEdge.value = undefined;
    selectedId.value = Number(params.data.id);
  } else if (params.dataType === "edge") {
    const b = params.data.binding as ModelRelationBinding;
    selectedEdge.value = b.id;
    selectedId.value = b.source_model;
  }
}

let resizeObserver: ResizeObserver | null = null;

onMounted(async () => {
  chart = echarts.init(chartRef.value!);
  chart.on("click", onChartClick);
  resizeObserver = new ResizeObserver(() => {
    if (!editing.value) chart?.resize();
  });
  resizeObserver.observe(chartRef.value!);
  await load();
});

onActivated(() => chart?.resize());

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  chart?.dispose();
  chart = null;
});

watch(
  () => serviceTrees.canManage,
  canManage => {
    if (!canManage && editing.value) closeEditor();
  }
);
watch([enabledRelations, layout], () => render(), { deep: true });
</script>

<template>
  <div class="graph-page">
    <div v-show="!editing" class="graph-toolbar">
      <div class="toolbar-left">
        <span class="page-title">关系图谱</span>
        <span class="stat">{{ models.length }} 个模型</span>
        <span class="stat">{{ bindings.length }} 条关联</span>
        <span class="stat">{{ relationTypes.length }} 种关系</span>
      </div>
      <div class="toolbar-right">
        <n-button
          v-if="serviceTrees.canManage"
          type="primary"
          size="small"
          :disabled="loading"
          @click="openEditor()"
          ><template #icon><TreeIcon /></template>服务树管理</n-button
        >
        <n-button
          v-if="serviceTrees.error"
          size="small"
          @click="serviceTrees.load(true)"
          >重试加载服务树</n-button
        >
        <n-radio-group
          v-model:value="layout"
          size="small"
          class="layout-switch"
        >
          <n-radio-button value="force">力导向</n-radio-button>
          <n-radio-button value="circular">环形</n-radio-button>
        </n-radio-group>
        <n-button size="small" :loading="loading" @click="load">刷新</n-button>
      </div>
    </div>

    <div v-show="!editing" class="graph-body">
      <aside class="graph-legend">
        <div class="legend-title">关系类型</div>
        <div
          v-for="t in relationTypes"
          :key="t.code"
          class="legend-item"
          :class="{ disabled: !enabledRelations.includes(t.code) }"
          @click="toggleRelation(t.code)"
        >
          <span class="legend-line" :style="{ background: t.color }" />
          <span class="legend-name">{{ t.name }}</span>
          <span class="legend-count">{{ t.count }}</span>
        </div>
        <n-empty
          v-if="!relationTypes.length"
          description="暂无关联，去模型配置里创建"
          size="small"
          class="legend-empty"
        />
      </aside>

      <div class="graph-canvas">
        <div ref="chartRef" class="graph-chart" />
        <div v-if="loading" class="canvas-loading">
          <n-spin size="medium" />
        </div>
      </div>

      <transition name="slide">
        <aside v-if="selectedModel" class="graph-detail">
          <div class="detail-header">
            <span
              class="detail-icon"
              :style="{ color: modelIconColor(selectedModel.icon) }"
            >
              <IconifyIconOnline :icon="selectedModel.icon" width="22" />
            </span>
            <div class="detail-title">
              <div class="detail-name">{{ selectedModel.name }}</div>
              <div class="detail-code">{{ selectedModel.code }}</div>
            </div>
            <n-button text size="small" @click="selectedId = null">
              <IconifyIconOnline icon="ri:close-line" width="16" />
            </n-button>
          </div>
          <div class="detail-meta">
            <span>实例 {{ selectedModel.instance_count }}</span>
            <span v-if="selectedModel.group_name">
              分组 {{ selectedModel.group_name }}
            </span>
          </div>
          <div class="detail-relations">
            <div v-for="b in selectedBindings" :key="b.id" class="detail-rel">
              <span
                class="rel-dot"
                :style="{ background: relationColor(b.relation_code) }"
              />
              <template v-if="b.outbound">
                <span class="rel-model self">{{ b.source_model_name }}</span>
                <span class="rel-arrow">
                  {{ b.relation_is_symmetric ? "—" : "→" }}
                </span>
                <span class="rel-model">{{ b.target_model_name }}</span>
              </template>
              <template v-else>
                <span class="rel-model">{{ b.source_model_name }}</span>
                <span class="rel-arrow">
                  {{ b.relation_is_symmetric ? "—" : "→" }}
                </span>
                <span class="rel-model self">{{ b.target_model_name }}</span>
              </template>
              <span class="rel-name">
                {{ b.relation_name }} {{ CARDINALITY_SHORT[b.cardinality] }}
              </span>
            </div>
            <div v-if="!selectedBindings.length" class="detail-none">
              暂无关联
            </div>
          </div>
          <n-button
            v-if="
              serviceTrees.canManage &&
              selectedBindings.some(b => b.source_model !== b.target_model)
            "
            type="primary"
            size="small"
            block
            @click="openEditor(selectedModel.id, selectedEdge)"
            >{{
              selectedEdge ? "使用此关联创建服务树" : "以此为根创建服务树"
            }}</n-button
          >
          <n-button size="small" block @click="goModelConfig">
            前往模型配置
          </n-button>
        </aside>
      </transition>
    </div>
    <ServiceTreeManager
      v-if="editing && serviceTrees.canManage"
      :initial="editing"
      :models="models"
      :bindings="bindings"
      @close="closeEditor"
    />
  </div>
</template>

<style scoped lang="scss">
.graph-page {
  display: flex;
  flex-direction: column;
  /* 60px 导航栏 + 内容区上下 padding（与模型配置页一致，不再自加内边距） */
  height: calc(100vh - 60px - 28px);
  box-sizing: border-box;
}

.graph-toolbar {
  flex-wrap: wrap;
  gap: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
  margin-bottom: 12px;

  .toolbar-left {
    display: flex;
    align-items: center;
    gap: 16px;
  }

  .page-title {
    font-size: 15px;
    font-weight: 600;
    color: #1e293b;
  }

  .stat {
    font-size: 12px;
    color: #94a3b8;
  }

  .toolbar-right {
    flex-wrap: wrap;
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .layout-switch {
    :deep(.n-radio-button) {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      line-height: 1;
    }

    :deep(.n-radio__label) {
      padding: 0;
      font-size: 14px;
      line-height: 1;
    }
  }
}

.graph-body {
  position: relative;
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 12px;
}

.graph-legend {
  width: 168px;
  flex-shrink: 0;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
  padding: 14px 12px;
  overflow-y: auto;

  .legend-title {
    font-size: 12px;
    font-weight: 600;
    color: #64748b;
    margin-bottom: 10px;
  }

  .legend-item {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 8px;
    border-radius: 6px;
    cursor: pointer;
    user-select: none;

    &:hover {
      background: #f1f5f9;
    }

    &.disabled {
      opacity: 0.35;

      .legend-line {
        background: #cbd5e1 !important;
      }
    }
  }

  .legend-line {
    width: 18px;
    height: 3px;
    border-radius: 2px;
    flex-shrink: 0;
  }

  .legend-name {
    flex: 1;
    font-size: 12px;
    color: #334155;
  }

  .legend-count {
    font-size: 11px;
    color: #94a3b8;
  }

  .legend-empty {
    margin-top: 24px;
  }
}

.graph-canvas {
  position: relative;
  flex: 1;
  min-width: 0;
  background-color: #fbfcfe;
  background-image: radial-gradient(circle, #e2e8f0 1px, transparent 1px);
  background-size: 22px 22px;
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);

  .graph-chart {
    width: 100%;
    height: 100%;
  }

  .canvas-loading {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
  }
}

.graph-detail {
  position: absolute;
  top: 12px;
  right: 12px;
  width: 280px;
  max-height: calc(100% - 24px);
  overflow-y: auto;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
  box-shadow: 0 4px 16px rgb(15 23 42 / 12%);
  padding: 14px;
  z-index: 10;

  .detail-header {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .detail-icon {
    display: flex;
    align-items: center;
  }

  .detail-title {
    flex: 1;
    min-width: 0;
  }

  .detail-name {
    font-size: 14px;
    font-weight: 600;
    color: #1e293b;
  }

  .detail-code {
    font-size: 11px;
    color: #94a3b8;
  }

  .detail-meta {
    display: flex;
    gap: 12px;
    margin: 10px 0;
    font-size: 12px;
    color: #64748b;
  }

  .detail-relations {
    margin-bottom: 12px;
  }

  .detail-rel {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 0;
    font-size: 12px;
    border-bottom: 1px dashed #f1f5f9;

    &:last-child {
      border-bottom: none;
    }
  }

  .rel-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .rel-model {
    color: #475569;

    &.self {
      font-weight: 600;
      color: #1e293b;
    }
  }

  .rel-arrow {
    color: #94a3b8;
  }

  .rel-name {
    margin-left: auto;
    font-size: 11px;
    color: #94a3b8;
  }

  .detail-none {
    padding: 12px 0;
    text-align: center;
    font-size: 12px;
    color: #94a3b8;
  }
}

.slide-enter-active,
.slide-leave-active {
  transition: all 0.25s ease;
}

.slide-enter-from,
.slide-leave-to {
  opacity: 0;
  transform: translateX(12px);
}
</style>
