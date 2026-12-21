// 各云厂商公开文档中的真实地域，供接入时直接勾选。
// 来源：阿里云 ECS 地域和可用区、腾讯云 地域和可用区、华为云 地区和终端节点、AWS 区域列表。
// 金融云、专属云等受限地域仍可通过手动输入或 CMDB 选择补充。
export type RegionOption = { code: string; name: string };
export type RegionGroup = { label: string; regions: RegionOption[] };

export const cloudRegions: Record<string, RegionGroup[]> = {
  aliyun: [
    {
      label: "中国地区",
      regions: [
        { code: "cn-hangzhou", name: "华东1（杭州）" },
        { code: "cn-shanghai", name: "华东2（上海）" },
        { code: "cn-qingdao", name: "华北1（青岛）" },
        { code: "cn-beijing", name: "华北2（北京）" },
        { code: "cn-zhangjiakou", name: "华北3（张家口）" },
        { code: "cn-huhehaote", name: "华北5（呼和浩特）" },
        { code: "cn-wulanchabu", name: "华北6（乌兰察布）" },
        { code: "cn-wuhan-lr", name: "华中1（武汉-本地地域）" },
        { code: "cn-shenzhen", name: "华南1（深圳）" },
        { code: "cn-heyuan", name: "华南2（河源）" },
        { code: "cn-guangzhou", name: "华南3（广州）" },
        { code: "cn-chengdu", name: "西南1（成都）" },
        { code: "cn-zhongwei", name: "西北2（中卫）" },
        { code: "cn-hongkong", name: "中国香港" }
      ]
    },
    {
      label: "其他国家和地区",
      regions: [
        { code: "ap-southeast-1", name: "新加坡" },
        { code: "ap-southeast-3", name: "马来西亚（吉隆坡）" },
        { code: "ap-southeast-5", name: "印度尼西亚（雅加达）" },
        { code: "ap-southeast-6", name: "菲律宾（马尼拉）" },
        { code: "ap-southeast-7", name: "泰国（曼谷）" },
        { code: "ap-southeast-8", name: "马来西亚（柔佛州）" },
        { code: "ap-northeast-1", name: "日本（东京）" },
        { code: "ap-northeast-2", name: "韩国（首尔）" },
        { code: "us-west-1", name: "美国（硅谷）" },
        { code: "us-east-1", name: "美国（弗吉尼亚）" },
        { code: "eu-central-1", name: "德国（法兰克福）" },
        { code: "eu-west-1", name: "英国（伦敦）" },
        { code: "eu-west-2", name: "法国（巴黎）" },
        { code: "eu-west-3", name: "荷兰（阿姆斯特丹）" },
        { code: "me-east-1", name: "阿联酋（迪拜）" },
        { code: "me-central-1", name: "沙特（利雅得）" },
        { code: "na-south-1", name: "墨西哥" },
        { code: "sa-east-1", name: "巴西（圣保罗）" }
      ]
    }
  ],
  tencent: [
    {
      label: "中国地区",
      regions: [
        { code: "ap-beijing", name: "华北地区（北京）" },
        { code: "ap-shanghai", name: "华东地区（上海）" },
        { code: "ap-nanjing", name: "华东地区（南京）" },
        { code: "ap-guangzhou", name: "华南地区（广州）" },
        { code: "ap-guangzhou-open", name: "华南地区（广州Open）" },
        { code: "ap-chengdu", name: "西南地区（成都）" },
        { code: "ap-chongqing", name: "西南地区（重庆）" },
        { code: "ap-zhongwei", name: "西北地区（中卫）" },
        { code: "ap-qingyuan", name: "华南地区（清远）" },
        { code: "ap-hongkong", name: "港澳台地区（中国香港）" },
        { code: "ap-beijing-fsi", name: "北京金融" },
        { code: "ap-shanghai-fsi", name: "上海金融" },
        { code: "ap-shenzhen-fsi", name: "深圳金融" },
        { code: "ap-shanghai-adc", name: "上海自动驾驶云" }
      ]
    },
    {
      label: "亚太与中东",
      regions: [
        { code: "ap-singapore", name: "新加坡" },
        { code: "ap-jakarta", name: "雅加达" },
        { code: "ap-seoul", name: "首尔" },
        { code: "ap-tokyo", name: "东京" },
        { code: "ap-bangkok", name: "曼谷" },
        { code: "me-saudi-arabia", name: "沙特阿拉伯" }
      ]
    },
    {
      label: "欧美地区",
      regions: [
        { code: "na-siliconvalley", name: "美国（硅谷）" },
        { code: "na-ashburn", name: "美国（弗吉尼亚）" },
        { code: "na-toronto", name: "加拿大（多伦多）" },
        { code: "sa-saopaulo", name: "巴西（圣保罗）" },
        { code: "eu-frankfurt", name: "德国（法兰克福）" },
        { code: "eu-moscow", name: "俄罗斯（莫斯科）" }
      ]
    }
  ],
  huawei: [
    {
      label: "中国大陆",
      regions: [
        { code: "cn-north-1", name: "华北-北京一" },
        { code: "cn-north-2", name: "华北-北京二" },
        { code: "cn-north-4", name: "华北-北京四" },
        { code: "cn-north-9", name: "华北-乌兰察布一" },
        { code: "cn-east-2", name: "华东-上海二" },
        { code: "cn-east-3", name: "华东-上海一" },
        { code: "cn-south-1", name: "华南-广州" },
        { code: "cn-south-2", name: "华南-深圳" },
        { code: "cn-south-4", name: "华南-广州-友好用户环境" },
        { code: "cn-southwest-2", name: "西南-贵阳一" }
      ]
    },
    {
      label: "亚太地区",
      regions: [
        { code: "ap-southeast-1", name: "中国-香港" },
        { code: "ap-southeast-2", name: "亚太-曼谷" },
        { code: "ap-southeast-3", name: "亚太-新加坡" },
        { code: "ap-southeast-4", name: "亚太-雅加达" },
        { code: "my-kualalumpur-1", name: "亚太-吉隆坡-OP6" }
      ]
    },
    {
      label: "欧洲、中东与非洲",
      regions: [
        { code: "eu-west-0", name: "欧洲-巴黎" },
        { code: "eu-west-101", name: "欧洲-都柏林" },
        { code: "ru-northwest-2", name: "俄罗斯-莫斯科二" },
        { code: "tr-west-1", name: "土耳其-伊斯坦布尔" },
        { code: "me-east-1", name: "中东-利雅得" },
        { code: "af-south-1", name: "非洲-约翰内斯堡" }
      ]
    },
    {
      label: "拉美地区",
      regions: [
        { code: "na-mexico-1", name: "拉美-墨西哥城一" },
        { code: "la-north-2", name: "拉美-墨西哥城二" },
        { code: "la-south-2", name: "拉美-圣地亚哥" },
        { code: "sa-brazil-1", name: "拉美-圣保罗一" }
      ]
    }
  ],
  aws: [
    {
      label: "北美",
      regions: [
        { code: "us-east-1", name: "美国东部（弗吉尼亚北部）" },
        { code: "us-east-2", name: "美国东部（俄亥俄）" },
        { code: "us-west-1", name: "美国西部（加利福尼亚北部）" },
        { code: "us-west-2", name: "美国西部（俄勒冈）" },
        { code: "ca-central-1", name: "加拿大（中部）" },
        { code: "ca-west-1", name: "加拿大（卡尔加里）" },
        { code: "mx-central-1", name: "墨西哥（中部）" }
      ]
    },
    {
      label: "欧洲",
      regions: [
        { code: "eu-west-1", name: "欧洲（爱尔兰）" },
        { code: "eu-west-2", name: "欧洲（伦敦）" },
        { code: "eu-west-3", name: "欧洲（巴黎）" },
        { code: "eu-central-1", name: "欧洲（法兰克福）" },
        { code: "eu-central-2", name: "欧洲（苏黎世）" },
        { code: "eu-north-1", name: "欧洲（斯德哥尔摩）" },
        { code: "eu-south-1", name: "欧洲（米兰）" },
        { code: "eu-south-2", name: "欧洲（西班牙）" }
      ]
    },
    {
      label: "亚太",
      regions: [
        { code: "ap-northeast-1", name: "亚太（东京）" },
        { code: "ap-northeast-2", name: "亚太（首尔）" },
        { code: "ap-northeast-3", name: "亚太（大阪）" },
        { code: "ap-southeast-1", name: "亚太（新加坡）" },
        { code: "ap-southeast-2", name: "亚太（悉尼）" },
        { code: "ap-southeast-3", name: "亚太（雅加达）" },
        { code: "ap-southeast-4", name: "亚太（墨尔本）" },
        { code: "ap-south-1", name: "亚太（孟买）" },
        { code: "ap-south-2", name: "亚太（海得拉巴）" },
        { code: "ap-east-1", name: "亚太（中国香港）" }
      ]
    },
    {
      label: "中东、非洲与南美",
      regions: [
        { code: "me-south-1", name: "中东（巴林）" },
        { code: "me-central-1", name: "中东（阿联酋）" },
        { code: "il-central-1", name: "以色列（特拉维夫）" },
        { code: "af-south-1", name: "非洲（开普敦）" },
        { code: "sa-east-1", name: "南美（圣保罗）" }
      ]
    },
    {
      label: "中国区（独立分区，需中国区账号）",
      regions: [
        { code: "cn-north-1", name: "中国（北京）" },
        { code: "cn-northwest-1", name: "中国（宁夏）" }
      ]
    }
  ]
};
