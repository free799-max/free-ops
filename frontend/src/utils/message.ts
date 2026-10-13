import { createDiscreteApi } from "naive-ui";

type messageTypes = "info" | "success" | "warning" | "error";

interface MessageParams {
  /** 消息类型，可选 `info` 、`success` 、`warning` 、`error` ，默认 `info` */
  type?: messageTypes;
  /** 显示时间，单位为毫秒。设为 `0` 则不会自动关闭，默认 info/success 2000、warning 5000、error 6000 */
  duration?: number;
  /** 是否显示关闭按钮，默认值 `false` */
  closable?: boolean;
  /** 关闭时的回调函数 */
  onClose?: Function | null;
}

const { message: naiveMessage } = createDiscreteApi(["message"]);

/** 各类型默认显示时长：错误/警告需要阅读时间，给长一些 */
const DEFAULT_DURATION: Record<messageTypes, number> = {
  info: 2000,
  success: 2000,
  warning: 5000,
  error: 6000
};

/**
 * `Message` 消息提示函数（基于 naive-ui）
 */
const message = (content: string, params?: MessageParams) => {
  const { type = "info", closable = false, onClose } = params ?? {};
  const duration = params?.duration ?? DEFAULT_DURATION[type];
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
