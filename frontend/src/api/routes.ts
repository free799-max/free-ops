const assetPage = "/assets/navigation";

/** 与首页一样，单个可见子项直接显示为一级菜单。模型订阅只决定页面内的列表。 */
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
        module: "cmdb"
      },
      children: [
        {
          path: assetPage,
          name: "AssetsNavigation",
          component: "cmdb/assets/index",
          meta: { title: "资产数据" }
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
