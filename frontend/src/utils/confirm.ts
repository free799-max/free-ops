import type { VNodeChild } from "vue";
import { useDialog } from "naive-ui";

export interface ConfirmOptions {
  /** 标题，建议用动词短语，如「解绑凭证」 */
  title: string;
  /** 正文，支持字符串或渲染函数 */
  content?: string | (() => VNodeChild);
  positiveText?: string;
  negativeText?: string;
  /** 危险操作：确认按钮显示为红色，默认 true */
  danger?: boolean;
  onConfirm?: () => void | Promise<void>;
}

/**
 * 全局二次确认弹窗。
 *
 * 所有确认统一走这里，避免各处 n-popconfirm / dialog 的按钮和字号大小不一。
 * 尺寸与字号由 `assets/style.css` 中的 `.app-confirm` 统一控制。
 *
 * 用法（setup 中调用一次）：
 * ```ts
 * const confirm = useConfirm();
 * confirm({
 *   title: "解绑凭证",
 *   content: "确认解绑该凭证？",
 *   positiveText: "解绑",
 *   onConfirm: () => unbind(usage)
 * });
 * ```
 */
export function useConfirm() {
  const dialog = useDialog();

  return (options: ConfirmOptions) => {
    const {
      title,
      content,
      positiveText = "确定",
      negativeText = "取消",
      danger = true,
      onConfirm
    } = options;

    dialog.warning({
      class: "app-confirm",
      title,
      content,
      positiveText,
      negativeText,
      positiveButtonProps: {
        size: "small",
        type: danger ? "error" : "primary"
      },
      negativeButtonProps: {
        size: "small"
      },
      onPositiveClick: () => onConfirm?.()
    });
  };
}
