<script setup lang="ts">
import { computed, ref } from "vue";
import { useElementSize } from "@vueuse/core";

const el = ref<SVGSVGElement>();
const { width } = useElementSize(el);

/** 单条路径画出完整 Chrome 标签外形（左右 S 曲线固定 17px 宽，
 * 中间平顶随标签宽度伸缩），内部无拼接，杜绝任何接缝线 */
const d = computed(() => {
  const w = Math.max(width.value, 40);
  const r = (n: number) => Math.round(n * 100) / 100;
  return [
    `M17 0H${r(w - 17)}`,
    `C${r(w - 12.5)} 0 ${r(w - 9)} 3.5 ${r(w - 9)} 8`,
    "V26",
    `C${r(w - 9)} 30.5 ${r(w - 4.5)} 34 ${r(w)} 34`,
    "H0",
    "C4.5 34 9 30.5 9 26",
    "V8",
    "C9 3.5 12.5 0 17 0",
    "Z"
  ].join("");
});

const vb = computed(() => `0 0 ${Math.max(width.value, 40)} 34`);
</script>

<template>
  <svg
    ref="el"
    class="chrome-bg"
    :viewBox="vb"
    preserveAspectRatio="none"
    aria-hidden="true"
  >
    <path :d="d" fill="currentColor" />
  </svg>
</template>
