const assetPage = "/assets/navigation";

/** 服务树使用固定路由，侧栏根据当前用户可见的树生成菜单。 */
export const getAsyncRoutes = async () => ({
  success: true,
  data: [
    {
      path: "/assets",
      name: "Assets",
      redirect: assetPage,
      meta: {
        icon: "ri/archive-line",
        title: "资产数据",
        rank: 1,
        module: "cmdb",
        flatMenu: true
      },
      children: [
        {
          path: assetPage,
          name: "AssetsNavigation",
          component: "cmdb/assets/index",
          meta: { title: "资产数据" }
        },
        {
          path: "/assets/tree/:treeId(\\d+)",
          name: "AssetServiceTree",
          component: "cmdb/assets/index",
          meta: { title: "服务树", showLink: false }
        },
        // 兼容已有书签和订阅页的模型链接，统一进入双栏页。
        {
          path: "/assets/model/:code",
          name: "AssetModelLink",
          redirect: assetPage,
          meta: { title: "资产数据", showLink: false }
        },
        {
          path: "/assets/group/:groupId",
          name: "AssetGroupLink",
          redirect: assetPage,
          meta: { title: "资产数据", showLink: false }
        }
      ]
    }
  ]
});
