/** 复制文本到剪贴板：优先 clipboard API，非 HTTPS 环境降级 textarea + execCommand */
export async function copyText(text: string): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // clipboard API 不可用时继续走 execCommand 降级
    }
  }
  try {
    const prevActive = document.activeElement as HTMLElement | null;
    // 弹窗/抽屉的焦点陷阱会把焦点拉回容器内，临时输入框必须挂在当前弹窗容器内才能保持选中
    const dialogs = document.querySelectorAll(
      ".n-modal, .n-drawer, [role='dialog']"
    );
    const parent = (
      dialogs.length ? dialogs[dialogs.length - 1] : document.body
    ) as HTMLElement;
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    ta.style.top = "0";
    ta.style.opacity = "0";
    parent.appendChild(ta);
    ta.focus({ preventScroll: true });
    ta.select();
    ta.setSelectionRange(0, text.length);
    const ok = document.execCommand("copy");
    parent.removeChild(ta);
    if (prevActive) prevActive.focus({ preventScroll: true });
    return ok;
  } catch {
    return false;
  }
}
