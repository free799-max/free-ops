import type { App } from "vue";
import { getCurrentInstance, onMounted, nextTick } from "vue";
import formCreate from "@form-create/element-ui";
import install from "@form-create/element-ui/auto-import";
import FcDesigner from "@form-create/designer";
import {
  ElAlert,
  ElAside,
  ElBadge,
  ElCard,
  ElCollapse,
  ElCollapseItem,
  ElContainer,
  ElDivider,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElFooter,
  ElFormItem,
  ElHeader,
  ElMain,
  ElMenu,
  ElMenuItem,
  ElOption,
  ElPopconfirm,
  ElTable,
  ElTableColumn,
  ElTabPane,
  ElTabs,
  ElTag,
  ElText,
  ElTransfer
} from "element-plus";
import "element-plus/dist/index.css";
import "@form-create/designer/dist/components.es.js";
import { previewComponents } from "./previewComponents";

formCreate.use(install);

const extraComponents = [
  ElAlert,
  ElAside,
  ElBadge,
  ElCard,
  ElCollapse,
  ElCollapseItem,
  ElContainer,
  ElDivider,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElFooter,
  ElFormItem,
  ElHeader,
  ElMain,
  ElMenu,
  ElMenuItem,
  ElOption,
  ElPopconfirm,
  ElTable,
  ElTableColumn,
  ElTabPane,
  ElTabs,
  ElTag,
  ElText,
  ElTransfer,
  ...previewComponents
];

let installedApps = new WeakSet<App>();

function uniqueFieldKey() {
  return `F${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;
}

function makeCustomRule(option: {
  name: string;
  label: string;
  icon: string;
  title: string;
  props: Record<string, any>;
  propsConfig: Array<Record<string, any>>;
}) {
  return {
    icon: option.icon,
    label: option.label,
    name: option.name,
    event: ["change"],
    rule() {
      return {
        type: option.name,
        field: uniqueFieldKey(),
        title: option.title,
        info: "",
        $required: false,
        props: { ...option.props }
      };
    },
    props() {
      return option.propsConfig.map(item => ({ ...item }));
    }
  };
}

const customRules = [
  makeCustomRule({
    name: "TicketUserSelect",
    label: "用户选择器",
    icon: "icon-address",
    title: "用户选择器",
    props: { placeholder: "请选择用户", multiple: false },
    propsConfig: [
      { type: "switch", field: "multiple", title: "是否多选" },
      { type: "input", field: "placeholder", title: "占位提示" }
    ]
  }),
  makeCustomRule({
    name: "TicketProjectSelect",
    label: "项目选择器",
    icon: "icon-folder",
    title: "项目选择器",
    props: { placeholder: "请选择项目" },
    propsConfig: [{ type: "input", field: "placeholder", title: "占位提示" }]
  }),
  makeCustomRule({
    name: "TicketAssetSelect",
    label: "资产选择器",
    icon: "icon-data",
    title: "资产选择器",
    props: { placeholder: "请选择资产", model_code: "project" },
    propsConfig: [
      { type: "input", field: "placeholder", title: "占位提示" },
      { type: "input", field: "model_code", title: "CMDB 模型编码" }
    ]
  }),
  makeCustomRule({
    name: "TicketEmailInput",
    label: "邮箱",
    icon: "icon-email",
    title: "邮箱",
    props: { placeholder: "请输入邮箱地址" },
    propsConfig: [{ type: "input", field: "placeholder", title: "占位提示" }]
  }),
  makeCustomRule({
    name: "TicketLinkInput",
    label: "链接",
    icon: "icon-link",
    title: "链接",
    props: { placeholder: "请输入链接地址" },
    propsConfig: [{ type: "input", field: "placeholder", title: "占位提示" }]
  }),
  makeCustomRule({
    name: "TicketRichText",
    label: "富文本",
    icon: "icon-textarea",
    title: "富文本",
    props: { placeholder: "请输入内容" },
    propsConfig: [{ type: "input", field: "placeholder", title: "占位提示" }]
  })
];

export function setupFormDesigner(designer: any) {
  if (!designer) return;
  designer.addMenu({ name: "system", title: "系统字段", list: [] });
  customRules.forEach(rule => {
    designer.addComponent(rule);
    designer.appendMenuItem("system", {
      icon: rule.icon,
      name: rule.name,
      label: rule.label
    });
  });
}

export function setupFcDesigner(app: App) {
  if (installedApps.has(app)) return;
  installedApps.add(app);
  extraComponents.forEach(component => {
    if (component?.name && !app.component(component.name)) {
      app.component(component.name, component);
    }
  });
  app.use(formCreate);
  app.use(FcDesigner);
}

export function useFcDesigner() {
  const instance = getCurrentInstance();
  if (instance) {
    setupFcDesigner(instance.appContext.app);
  }
}

export function useFormCreateDesigner(designerRef: { value: any }) {
  onMounted(async () => {
    await nextTick();
    setupFormDesigner(designerRef.value);
  });
}
