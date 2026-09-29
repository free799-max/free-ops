import { createDiscreteApi } from "naive-ui";

type messageTypes = "info" | "success" | "warning" | "error";

interface MessageParams {
  /** 消息类型，可选 `info` 、`success` 、`warning` 、`error` ，默认 `info` */
  type?: messageTypes;
  /** 显示时间，单位为毫秒。设为 `0` 则不会自动关闭，默认 `2000` */
  duration?: number;
  /** 是否显示关闭按钮，默认值 `false` */
  closable?: boolean;
  /** 关闭时的回调函数 */
  onClose?: Function | null;
}

const { message: naiveMessage } = createDiscreteApi(["message"]);

/**
 * `Message` 消息提示函数（基于 naive-ui）
 */
const message = (content: string, params?: MessageParams) => {
  const {
    type = "info",
    duration = 2000,
    closable = false,
    onClose
  } = params ?? {};
  return naiveMessage[type](content, {
    duration,
    closable,
    onClose: () => (onClose ? onClose() : null)
  });
};

/**
 * 关闭所有 `Message` 消息提示函数
 */
const closeAllMessage = (): void => naiveMessage.destroyAll();

export { message, closeAllMessage };
