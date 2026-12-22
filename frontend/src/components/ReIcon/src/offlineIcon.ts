// 这里存放本地图标，在 src/layout/index.vue 文件中加载，避免在首启动加载
import { getSvgInfo } from "@pureadmin/utils";
import { addIcon } from "@iconify/vue/dist/offline";

// https://icon-sets.iconify.design/ep/?keyword=ep
import EpHomeFilled from "~icons/ep/home-filled?raw";

// https://icon-sets.iconify.design/ri/?keyword=ri
import RiArchiveLine from "~icons/ri/archive-line?raw";
import RiSearchLine from "~icons/ri/search-line?raw";
import RiInformationLine from "~icons/ri/information-line?raw";
import RiEyeLine from "~icons/ri/eye-line?raw";
import RiEdit2Line from "~icons/ri/edit-2-line?raw";
import RiDeleteBin6Line from "~icons/ri/delete-bin-6-line?raw";
import RiAddLine from "~icons/ri/add-line?raw";
import RiCloseLine from "~icons/ri/close-line?raw";
import RiFilter3Line from "~icons/ri/filter-3-line?raw";
import RiFileCopyLine from "~icons/ri/file-copy-line?raw";

const icons = [
  // ep 图标集: https://icon-sets.iconify.design/ep/
  ["ep/home-filled", EpHomeFilled],
  // Remix Icon: https://github.com/Remix-Design/RemixIcon
  ["ri/archive-line", RiArchiveLine],
  ["ri/search-line", RiSearchLine],
  ["ri/information-line", RiInformationLine],
  ["ri/eye-line", RiEyeLine],
  ["ri/edit-2-line", RiEdit2Line],
  ["ri/delete-bin-6-line", RiDeleteBin6Line],
  ["ri/add-line", RiAddLine],
  ["ri/close-line", RiCloseLine],
  ["ri/filter-3-line", RiFilter3Line],
  ["ri/file-copy-line", RiFileCopyLine]
];

// 本地菜单图标，后端在路由的 icon 中返回对应的图标字符串并且前端在此处使用 addIcon 添加即可渲染菜单图标
icons.forEach(([name, icon]) => {
  addIcon(name as string, getSvgInfo(icon as string));
});
