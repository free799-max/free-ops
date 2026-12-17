import { defineComponent, h, onMounted, ref, watch } from "vue";
import { ElInput, ElOption, ElSelect } from "element-plus";
import { getOptionAssets, getOptionProjects, getOptionUsers } from "@/api/workflow";

type Option = { label: string; value: any };

function createSelectComponent(
  name: string,
  defaultPlaceholder: string,
  loader: (props: any) => Promise<Option[]>,
  extraProps: Record<string, any> = {},
  watchKeys: string[] = []
) {
  return defineComponent({
    name,
    inheritAttrs: false,
    props: {
      placeholder: { type: String, default: defaultPlaceholder },
      multiple: { type: Boolean, default: false },
      ...extraProps
    },
    setup(props, { attrs }) {
      const options = ref<Option[]>([]);
      const loading = ref(false);
      const load = async () => {
        loading.value = true;
        try {
          options.value = await loader(props);
        } catch {
          options.value = [];
        } finally {
          loading.value = false;
        }
      };
      onMounted(load);
      watchKeys.forEach(key => {
        watch(() => (props as any)[key], load);
      });
      return () =>
        h(
          ElSelect,
          {
            ...attrs,
            multiple: props.multiple,
            placeholder: props.placeholder,
            loading: loading.value,
            clearable: true,
            filterable: true,
            style: "width: 100%"
          },
          () =>
            options.value.map(item =>
              h(ElOption, {
                key: String(item.value),
                label: item.label,
                value: item.value
              })
            )
        );
    }
  });
}

function createInputComponent(name: string, defaultPlaceholder: string) {
  return defineComponent({
    name,
    inheritAttrs: false,
    props: {
      placeholder: { type: String, default: defaultPlaceholder }
    },
    setup(props, { attrs }) {
      return () =>
        h(ElInput, {
          ...attrs,
          placeholder: props.placeholder,
          style: "width: 100%"
        });
    }
  });
}

function createTextareaComponent(name: string, defaultPlaceholder: string) {
  return defineComponent({
    name,
    inheritAttrs: false,
    props: {
      placeholder: { type: String, default: defaultPlaceholder }
    },
    setup(props, { attrs }) {
      return () =>
        h(ElInput, {
          ...attrs,
          type: "textarea",
          rows: 3,
          placeholder: props.placeholder,
          style: "width: 100%"
        });
    }
  });
}

export const TicketUserSelect = createSelectComponent(
  "TicketUserSelect",
  "请选择用户",
  async () => {
    const res = await getOptionUsers({ limit: 200 });
    return (res.data || []).map(user => ({ label: user.label, value: user.id }));
  }
);

export const TicketProjectSelect = createSelectComponent(
  "TicketProjectSelect",
  "请选择项目",
  async () => {
    const res = await getOptionProjects();
    return (res.data || []).map(item => ({ label: item.label, value: item.id }));
  }
);

export const TicketAssetSelect = createSelectComponent(
  "TicketAssetSelect",
  "请选择资产",
  async props => {
    const res = await getOptionAssets(props.model_code || "project");
    return (res.data || []).map(item => ({ label: item.label, value: item.id }));
  },
  {
    model_code: { type: String, default: "project" }
  },
  ["model_code"]
);

export const TicketEmailInput = createInputComponent("TicketEmailInput", "请输入邮箱地址");

export const TicketLinkInput = createInputComponent("TicketLinkInput", "请输入链接地址");

export const TicketRichText = createTextareaComponent("TicketRichText", "请输入内容");

export const previewComponents = [
  TicketUserSelect,
  TicketProjectSelect,
  TicketAssetSelect,
  TicketEmailInput,
  TicketLinkInput,
  TicketRichText
];
