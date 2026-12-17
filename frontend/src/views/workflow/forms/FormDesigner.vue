<script setup lang="ts">
import { nextTick, onMounted, ref } from "vue";
import { useFcDesigner, setupFormDesigner } from "@/plugins/formCreate";
import type { FormField } from "@/api/workflow";
import {
  fieldsToRules,
  readDesignerRules,
  rulesToFields
} from "./formSchemaAdapter";

const props = withDefaults(
  defineProps<{
    fields?: FormField[];
  }>(),
  {
    fields: () => []
  }
);

const emit = defineEmits<{
  (e: "save"): void;
  (e: "back"): void;
}>();

useFcDesigner();

const designerRef = ref<any>(null);

const designerConfig = {
  switchType: [],
  autoActive: true,
  useTemplate: false,
  formOptions: {
    form: {
      labelWidth: "100px"
    }
  },
  fieldReadonly: false,
  hiddenDragMenu: false,
  hiddenDragBtn: false,
  hiddenMenu: ["subform", "aide", "layout"],
  hiddenItem: [
    "password",
    "rate",
    "timePicker",
    "timeRange",
    "slider",
    "dateRange",
    "colorPicker",
    "cascader",
    "upload",
    "elTransfer",
    "tree",
    "elTreeSelect",
    "fcEditor",
    "signaturePad",
    "group",
    "subForm",
    "tableForm",
    "tableFormColumn",
    "elAlert",
    "elButton",
    "elButtonGroup",
    "text",
    "fcTitle",
    "html",
    "elDivider",
    "elTag",
    "elImage",
    "fcRow",
    "fcTable",
    "elTabs",
    "space",
    "elCard",
    "collapse",
    "col",
    "elTabPane",
    "collapseItem",
    "elCollapse",
    "elCollapseItem"
  ],
  hiddenItemConfig: {},
  disabledItemConfig: {},
  showSaveBtn: false,
  showConfig: true,
  showBaseForm: true,
  showControl: true,
  showPropsForm: true,
  showEventForm: true,
  showValidateForm: true,
  showFormConfig: true,
  showInputData: true,
  showDevice: true,
  showLanguage: false,
  showAi: false,
  showJsonPreview: true,
  appendConfigData: []
};

onMounted(async () => {
  await nextTick();
  setupFormDesigner(designerRef.value);
  await nextTick();
  if (designerRef.value && props.fields.length) {
    designerRef.value.setRule(fieldsToRules(props.fields));
  }
});

function getFields(): FormField[] {
  return rulesToFields(readDesignerRules(designerRef.value), props.fields);
}

defineExpose({ getFields });
</script>

<template>
  <div class="form-designer">
    <fc-designer ref="designerRef" :config="designerConfig">
      <template #handle>
        <el-button size="small" plain @click="emit('back')">返回</el-button>
        <el-button size="small" type="primary" plain @click="emit('save')">
          保存表单
        </el-button>
      </template>
    </fc-designer>
  </div>
</template>

<style scoped>
.form-designer {
  height: calc(100vh - 80px);
  min-height: 620px;
  overflow: hidden;
  background: #fff;
  border-radius: 10px;
  box-shadow: var(--shadow-sm);
  --el-color-primary: #4f46e5;
  --el-color-primary-light-3: #847eed;
  --el-color-primary-light-5: #a5a1f2;
  --el-color-primary-light-7: #c7c4f7;
  --el-color-primary-light-8: #d8d6fa;
  --el-color-primary-light-9: #ebeafc;
  --el-color-primary-dark-2: #3f38b7;
  --el-border-radius-base: 6px;
}

.form-designer :deep(._fc-designer) {
  border-radius: 10px;
}

.form-designer :deep(._fc-l),
.form-designer :deep(._fc-m),
.form-designer :deep(._fc-r) {
  border-top: none;
}
</style>
