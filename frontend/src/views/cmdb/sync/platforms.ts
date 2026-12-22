import type { Component } from "vue";
import Aliyun from "~icons/simple-icons/alibabacloud";
import Tencent from "~icons/ri/cloud-line";
import Huawei from "~icons/simple-icons/huawei";
import Aws from "~icons/logos/aws";
import Openstack from "~icons/logos/openstack-icon";
import Netbox from "~icons/devicon/netbox";
import Inventory from "~icons/ri/file-list-3-line";
import AwsBadge from "~icons/mdi/amazon";
import OpenstackBadge from "~icons/devicon/openstack";
import CloudFill from "~icons/ri/cloud-fill";

export const providerLabels: Record<string, string> = {
  aliyun: "阿里云",
  tencent: "腾讯云",
  huawei: "华为云",
  aws: "AWS",
  openstack: "OpenStack",
  netbox: "NetBox",
  inventory: "机房管理清单"
};

export const providerBadges: Record<
  string,
  { icon: Component; color: string }
> = {
  aliyun: { icon: Aliyun, color: "#ff6a00" },
  tencent: { icon: CloudFill, color: "#006eff" },
  huawei: { icon: Huawei, color: "#ce1126" },
  aws: { icon: AwsBadge, color: "#d97706" },
  openstack: { icon: OpenstackBadge, color: "#ed1944" },
  netbox: { icon: Netbox, color: "#099887" },
  inventory: { icon: Inventory, color: "#635bdb" }
};

export const platforms: Record<string, { icon: Component; color: string }> = {
  aliyun: { icon: Aliyun, color: "#ff6a00" },
  tencent: { icon: Tencent, color: "#006eff" },
  huawei: { icon: Huawei, color: "#ce1126" },
  aws: { icon: Aws, color: "#ff9900" },
  openstack: { icon: Openstack, color: "#ed1944" },
  netbox: { icon: Netbox, color: "#099887" },
  inventory: { icon: Inventory, color: "#635bdb" }
};
