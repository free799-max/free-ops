import App from "./App.vue";
import router from "./router";
import naive from "naive-ui";
import { setupStore } from "@/store";
import { getPlatformConfig } from "./config";
import { MotionPlugin } from "@vueuse/motion";
// import { useEcharts } from "@/plugins/echarts";
import { createApp, type Directive } from "vue";
import { injectResponsiveStorage } from "@/utils/responsive";

// 引入全局设计系统样式（与 comic-auto-ui 一致）
import "./assets/style.css";
// 导入字体图标
import "./assets/iconfont/iconfont.js";
import "./assets/iconfont/iconfont.css";

const app = createApp(App);

// 自定义指令
import * as directives from "@/directives";
Object.keys(directives).forEach(key => {
  app.directive(key, (directives as { [key: string]: Directive })[key]);
});

// 全局注册@iconify/vue图标库
import {
  IconifyIconOffline,
  IconifyIconOnline,
  FontIcon
} from "./components/ReIcon";
app.component("IconifyIconOffline", IconifyIconOffline);
app.component("IconifyIconOnline", IconifyIconOnline);
app.component("FontIcon", FontIcon);

// 全局注册按钮级别权限组件
import { Auth } from "@/components/ReAuth";
import { Perms } from "@/components/RePerms";
app.component("Auth", Auth);
app.component("Perms", Perms);

getPlatformConfig(app).then(async config => {
  setupStore(app);
  app.use(router);
  await router.isReady();
  injectResponsiveStorage(app, config);
  app.use(MotionPlugin).use(naive);
  // .use(useEcharts);
  app.mount("#app");

  // 全局禁用浏览器拼写检查（输入框红色波浪线），动态插入的输入框同样生效
  const disableSpellcheck = (root: ParentNode) => {
    root.querySelectorAll("input, textarea").forEach(el => {
      (el as HTMLInputElement | HTMLTextAreaElement).spellcheck = false;
    });
  };
  disableSpellcheck(document.body);
  new MutationObserver(records => {
    for (const record of records) {
      record.addedNodes.forEach(node => {
        if (!(node instanceof HTMLElement)) return;
        if (
          node instanceof HTMLInputElement ||
          node instanceof HTMLTextAreaElement
        ) {
          node.spellcheck = false;
        }
        disableSpellcheck(node);
      });
    }
  }).observe(document.body, { childList: true, subtree: true });
});
