import { getSvgInfo } from "@pureadmin/utils";
import { addIcon } from "@iconify/vue/dist/offline";

// ---- 通用（Remix Icon，单色，用 color 着色）----
import RiServerLine from "~icons/ri/server-line?raw";
import RiDatabase2Line from "~icons/ri/database-2-line?raw";
import RiCloudLine from "~icons/ri/cloud-line?raw";
import RiComputerLine from "~icons/ri/computer-line?raw";
import RiMacbookLine from "~icons/ri/macbook-line?raw";
import RiSmartphoneLine from "~icons/ri/smartphone-line?raw";
import RiRouterLine from "~icons/ri/router-line?raw";
import RiGlobalLine from "~icons/ri/global-line?raw";
import RiWifiLine from "~icons/ri/wifi-line?raw";
import RiHardDrive2Line from "~icons/ri/hard-drive-2-line?raw";
import RiCpuLine from "~icons/ri/cpu-line?raw";
import RiApps2Line from "~icons/ri/apps-2-line?raw";
import RiInstanceLine from "~icons/ri/instance-line?raw";
import RiBox3Line from "~icons/ri/box-3-line?raw";
import RiStackLine from "~icons/ri/stack-line?raw";
import RiGitBranchLine from "~icons/ri/git-branch-line?raw";
import RiNodeTree from "~icons/ri/node-tree?raw";
import RiTerminalBoxLine from "~icons/ri/terminal-box-line?raw";
import RiShieldCheckLine from "~icons/ri/shield-check-line?raw";
import RiShieldKeyholeLine from "~icons/ri/shield-keyhole-line?raw";
import RiLock2Line from "~icons/ri/lock-2-line?raw";
import RiPrinterLine from "~icons/ri/printer-line?raw";
import RiCameraLine from "~icons/ri/camera-line?raw";
import RiBuilding2Line from "~icons/ri/building-2-line?raw";
import RiMapPin2Line from "~icons/ri/map-pin-2-line?raw";
import RiUser3Line from "~icons/ri/user-3-line?raw";
import RiTeamLine from "~icons/ri/team-line?raw";
import RiBriefcase4Line from "~icons/ri/briefcase-4-line?raw";
import RiFolder2Line from "~icons/ri/folder-2-line?raw";
import RiFileList3Line from "~icons/ri/file-list-3-line?raw";
import RiDashboardLine from "~icons/ri/dashboard-line?raw";
import RiCustomerService2Line from "~icons/ri/customer-service-2-line?raw";

// ---- 品牌图标（logos 集，多色）----
import LogosMysql from "~icons/logos/mysql?raw";
import LogosPostgresql from "~icons/logos/postgresql?raw";
import LogosMariadbIcon from "~icons/logos/mariadb-icon?raw";
import LogosOracle from "~icons/logos/oracle?raw";
import DevMssql from "~icons/devicon/microsoftsqlserver?raw";
import LogosMongodbIcon from "~icons/logos/mongodb-icon?raw";
import LogosRedis from "~icons/logos/redis?raw";
import LogosSqlite from "~icons/logos/sqlite?raw";
import LogosElasticsearch from "~icons/logos/elasticsearch?raw";
import LogosCassandra from "~icons/logos/cassandra?raw";
import LogosInfluxdbIcon from "~icons/logos/influxdb-icon?raw";
import LogosSnowflakeIcon from "~icons/logos/snowflake-icon?raw";
import LogosSolr from "~icons/logos/solr?raw";
import LogosImpala from "~icons/logos/impala?raw";
import LogosHadoop from "~icons/logos/hadoop?raw";
import DevSpark from "~icons/devicon/apachespark?raw";
import LogosKafkaIcon from "~icons/logos/kafka-icon?raw";
import LogosNginx from "~icons/logos/nginx?raw";
import LogosApache from "~icons/logos/apache?raw";
import LogosTomcat from "~icons/logos/tomcat?raw";
import LogosRabbitmqIcon from "~icons/logos/rabbitmq-icon?raw";
import LogosEtcd from "~icons/logos/etcd?raw";
import LogosKong from "~icons/logos/kong?raw";
import LogosEnvoy from "~icons/logos/envoy?raw";
import LogosDockerIcon from "~icons/logos/docker-icon?raw";
import LogosKubernetes from "~icons/logos/kubernetes?raw";
import LogosHelm from "~icons/logos/helm?raw";
import LogosVmware from "~icons/logos/vmware?raw";
import LogosAws from "~icons/logos/aws?raw";
import LogosAzure from "~icons/logos/microsoft-azure?raw";
import LogosGoogleCloud from "~icons/logos/google-cloud?raw";
import LogosOpenstackIcon from "~icons/logos/openstack-icon?raw";
import LogosWindowsIcon from "~icons/logos/microsoft-windows-icon?raw";
import LogosLinuxTux from "~icons/logos/linux-tux?raw";
import LogosUbuntu from "~icons/logos/ubuntu?raw";
import LogosCentosIcon from "~icons/logos/centos-icon?raw";
import LogosRedhatIcon from "~icons/logos/redhat-icon?raw";
import LogosDebian from "~icons/logos/debian?raw";
import LogosFedora from "~icons/logos/fedora?raw";
import LogosFreebsd from "~icons/logos/freebsd?raw";
import LogosApple from "~icons/logos/apple?raw";
import LogosZabbix from "~icons/logos/zabbix?raw";
import LogosPrometheus from "~icons/logos/prometheus?raw";
import LogosGrafana from "~icons/logos/grafana?raw";
import LogosKibana from "~icons/logos/kibana?raw";
import LogosLogstash from "~icons/logos/logstash?raw";
import LogosGraylog from "~icons/logos/graylog?raw";
import LogosSentry from "~icons/logos/sentry?raw";
import LogosSonarqube from "~icons/logos/sonarqube?raw";
import LogosJenkins from "~icons/logos/jenkins?raw";
import LogosGitlab from "~icons/logos/gitlab?raw";
import LogosAnsible from "~icons/logos/ansible?raw";
import LogosTerraform from "~icons/logos/terraform?raw";
import LogosJava from "~icons/logos/java?raw";
import LogosPython from "~icons/logos/python?raw";
import LogosGo from "~icons/logos/go?raw";
import LogosJavascript from "~icons/logos/javascript?raw";
import LogosTypescript from "~icons/logos/typescript?raw";
import LogosPhp from "~icons/logos/php?raw";
import LogosRuby from "~icons/logos/ruby?raw";
import LogosRust from "~icons/logos/rust?raw";
import LogosCplusplus from "~icons/logos/c-plusplus?raw";
import LogosNodejsIcon from "~icons/logos/nodejs-icon?raw";
import LogosDotnet from "~icons/logos/dotnet?raw";
import LogosKotlinIcon from "~icons/logos/kotlin-icon?raw";
import LogosSwift from "~icons/logos/swift?raw";
import LogosDart from "~icons/logos/dart?raw";
import LogosSpringIcon from "~icons/logos/spring-icon?raw";
import LogosDjangoIcon from "~icons/logos/django-icon?raw";
import LogosVue from "~icons/logos/vue?raw";
import LogosReact from "~icons/logos/react?raw";
import DevBash from "~icons/devicon/bash?raw";
import DevPowershell from "~icons/devicon/powershell?raw";
import LogosGitIcon from "~icons/logos/git-icon?raw";
import LogosJira from "~icons/logos/jira?raw";
import LogosConfluence from "~icons/logos/confluence?raw";
import LogosSlack from "~icons/logos/slack?raw";
import LogosAndroidIcon from "~icons/logos/android-icon?raw";

// ---- 品牌图标（simple-icons 集，单色，用 color 着品牌色）----
import SiClickhouse from "~icons/simple-icons/clickhouse?raw";
import SiConsul from "~icons/simple-icons/consul?raw";
import SiVault from "~icons/simple-icons/vault?raw";
import SiProxmox from "~icons/simple-icons/proxmox?raw";
import SiQemu from "~icons/simple-icons/qemu?raw";
import SiVirtualbox from "~icons/simple-icons/virtualbox?raw";
import SiLinuxcontainers from "~icons/simple-icons/linuxcontainers?raw";
import SiAlibabacloud from "~icons/simple-icons/alibabacloud?raw";
import SiHuawei from "~icons/simple-icons/huawei?raw";
import SiNutanix from "~icons/simple-icons/nutanix?raw";
import SiBytedance from "~icons/simple-icons/bytedance?raw";
import SiDeepin from "~icons/simple-icons/deepin?raw";
import SiOpenwrt from "~icons/simple-icons/openwrt?raw";
import SiMikrotik from "~icons/simple-icons/mikrotik?raw";
import SiCisco from "~icons/simple-icons/cisco?raw";
import SiJunipernetworks from "~icons/simple-icons/junipernetworks?raw";
import SiF5 from "~icons/simple-icons/f5?raw";
import SiFortinet from "~icons/simple-icons/fortinet?raw";
import SiPaloaltonetworks from "~icons/simple-icons/paloaltonetworks?raw";
import SiPfsense from "~icons/simple-icons/pfsense?raw";
import SiOpnsense from "~icons/simple-icons/opnsense?raw";
import SiWireguard from "~icons/simple-icons/wireguard?raw";
import SiOpenvpn from "~icons/simple-icons/openvpn?raw";
import SiUbiquiti from "~icons/simple-icons/ubiquiti?raw";
import SiNetgear from "~icons/simple-icons/netgear?raw";
import SiLinksys from "~icons/simple-icons/linksys?raw";
import SiWechat from "~icons/simple-icons/wechat?raw";
import SiIntel from "~icons/simple-icons/intel?raw";
import SiAmd from "~icons/simple-icons/amd?raw";
import SiNvidia from "~icons/simple-icons/nvidia?raw";
import SiArm from "~icons/simple-icons/arm?raw";
import SiRaspberrypi from "~icons/simple-icons/raspberrypi?raw";
import SiDell from "~icons/simple-icons/dell?raw";
import SiHp from "~icons/simple-icons/hp?raw";
import SiLenovo from "~icons/simple-icons/lenovo?raw";
import SiSupermicro from "~icons/simple-icons/supermicro?raw";
import SiFujitsu from "~icons/simple-icons/fujitsu?raw";
import SiHitachi from "~icons/simple-icons/hitachi?raw";

export interface ModelIconItem {
  /** iconify 图标名 */
  icon: string;
  /** 显示名称 */
  label: string;
  /** 单色图标的着色（多色品牌图标忽略此值） */
  color: string;
}

export interface ModelIconGroup {
  name: string;
  icons: ModelIconItem[];
}

/** 模型可选图标库，来自 ri / logos / simple-icons / devicon 集，离线注册无需联网 */
export const MODEL_ICON_GROUPS: ModelIconGroup[] = [
  {
    name: "通用",
    icons: [
      { icon: "ri:server-line", label: "服务器", color: "#3b82f6" },
      { icon: "ri:database-2-line", label: "数据库", color: "#8b5cf6" },
      { icon: "ri:cloud-line", label: "云服务", color: "#0ea5e9" },
      { icon: "ri:computer-line", label: "电脑", color: "#10b981" },
      { icon: "ri:macbook-line", label: "笔记本", color: "#64748b" },
      { icon: "ri:smartphone-line", label: "手机", color: "#f59e0b" },
      { icon: "ri:router-line", label: "路由器", color: "#14b8a6" },
      { icon: "ri:global-line", label: "网络", color: "#6366f1" },
      { icon: "ri:wifi-line", label: "无线网络", color: "#22c55e" },
      { icon: "ri:hard-drive-2-line", label: "存储", color: "#f97316" },
      { icon: "ri:cpu-line", label: "处理器", color: "#ef4444" },
      { icon: "ri:apps-2-line", label: "应用", color: "#a855f7" },
      { icon: "ri:instance-line", label: "中间件", color: "#06b6d4" },
      { icon: "ri:box-3-line", label: "容器", color: "#d946ef" },
      { icon: "ri:stack-line", label: "集群", color: "#0891b2" },
      { icon: "ri:git-branch-line", label: "代码仓库", color: "#f97316" },
      { icon: "ri:node-tree", label: "拓扑", color: "#10b981" },
      { icon: "ri:terminal-box-line", label: "终端", color: "#334155" },
      { icon: "ri:shield-check-line", label: "安全设备", color: "#16a34a" },
      { icon: "ri:shield-keyhole-line", label: "防火墙", color: "#84cc16" },
      { icon: "ri:lock-2-line", label: "密钥", color: "#eab308" },
      { icon: "ri:printer-line", label: "打印机", color: "#64748b" },
      { icon: "ri:camera-line", label: "摄像头", color: "#0ea5e9" },
      { icon: "ri:building-2-line", label: "机房", color: "#f97316" },
      { icon: "ri:map-pin-2-line", label: "位置", color: "#ef4444" },
      { icon: "ri:user-3-line", label: "人员", color: "#3b82f6" },
      { icon: "ri:team-line", label: "组织", color: "#8b5cf6" },
      { icon: "ri:briefcase-4-line", label: "业务", color: "#b45309" },
      { icon: "ri:folder-2-line", label: "目录", color: "#eab308" },
      { icon: "ri:file-list-3-line", label: "文档", color: "#64748b" },
      { icon: "ri:dashboard-line", label: "仪表盘", color: "#6366f1" },
      { icon: "ri:customer-service-2-line", label: "服务台", color: "#06b6d4" }
    ]
  },
  {
    name: "数据库",
    icons: [
      { icon: "logos:mysql", label: "MySQL", color: "#4479A1" },
      { icon: "logos:postgresql", label: "PostgreSQL", color: "#4169E1" },
      { icon: "logos:mariadb-icon", label: "MariaDB", color: "#003545" },
      { icon: "logos:oracle", label: "Oracle", color: "#F80000" },
      {
        icon: "devicon:microsoftsqlserver",
        label: "SQLServer",
        color: "#CC2927"
      },
      { icon: "logos:mongodb-icon", label: "MongoDB", color: "#47A248" },
      { icon: "logos:redis", label: "Redis", color: "#DC382D" },
      { icon: "logos:sqlite", label: "SQLite", color: "#003B57" },
      {
        icon: "logos:elasticsearch",
        label: "Elasticsearch",
        color: "#005571"
      },
      { icon: "logos:cassandra", label: "Cassandra", color: "#1287B1" },
      { icon: "logos:influxdb-icon", label: "InfluxDB", color: "#22ADF6" },
      {
        icon: "simple-icons:clickhouse",
        label: "ClickHouse",
        color: "#FFCC01"
      },
      { icon: "logos:snowflake-icon", label: "Snowflake", color: "#29B5E8" },
      { icon: "logos:solr", label: "Solr", color: "#D9411E" },
      { icon: "logos:impala", label: "Impala", color: "#007CC3" }
    ]
  },
  {
    name: "大数据",
    icons: [
      { icon: "logos:hadoop", label: "Hadoop", color: "#66CCFF" },
      { icon: "devicon:apachespark", label: "Spark", color: "#E25A1C" },
      { icon: "logos:kafka-icon", label: "Kafka", color: "#231F20" }
    ]
  },
  {
    name: "中间件",
    icons: [
      { icon: "logos:nginx", label: "Nginx", color: "#009639" },
      { icon: "logos:apache", label: "Apache", color: "#D22128" },
      { icon: "logos:tomcat", label: "Tomcat", color: "#F8DC75" },
      { icon: "logos:rabbitmq-icon", label: "RabbitMQ", color: "#FF6600" },
      { icon: "logos:etcd", label: "etcd", color: "#419EDA" },
      { icon: "simple-icons:consul", label: "Consul", color: "#F24C53" },
      { icon: "simple-icons:vault", label: "Vault", color: "#FFD814" },
      { icon: "logos:kong", label: "Kong", color: "#003459" },
      { icon: "logos:envoy", label: "Envoy", color: "#AC6199" }
    ]
  },
  {
    name: "容器与虚拟化",
    icons: [
      { icon: "logos:docker-icon", label: "Docker", color: "#2496ED" },
      { icon: "logos:kubernetes", label: "Kubernetes", color: "#326CE5" },
      { icon: "logos:helm", label: "Helm", color: "#0F1689" },
      { icon: "logos:vmware", label: "VMware", color: "#607078" },
      { icon: "simple-icons:proxmox", label: "Proxmox", color: "#E57000" },
      { icon: "simple-icons:qemu", label: "QEMU", color: "#FF6600" },
      {
        icon: "simple-icons:virtualbox",
        label: "VirtualBox",
        color: "#2F61B4"
      },
      {
        icon: "simple-icons:linuxcontainers",
        label: "LXC",
        color: "#333333"
      }
    ]
  },
  {
    name: "云",
    icons: [
      { icon: "logos:aws", label: "AWS", color: "#FF9900" },
      { icon: "logos:microsoft-azure", label: "Azure", color: "#0089D6" },
      { icon: "logos:google-cloud", label: "Google云", color: "#4285F4" },
      {
        icon: "simple-icons:alibabacloud",
        label: "阿里云",
        color: "#FF6A00"
      },
      { icon: "simple-icons:huawei", label: "华为云", color: "#FF0000" },
      { icon: "logos:openstack-icon", label: "OpenStack", color: "#ED1944" },
      { icon: "simple-icons:nutanix", label: "Nutanix", color: "#024DA1" },
      { icon: "simple-icons:bytedance", label: "字节云", color: "#325AB4" }
    ]
  },
  {
    name: "操作系统",
    icons: [
      {
        icon: "logos:microsoft-windows-icon",
        label: "Windows",
        color: "#0078D6"
      },
      { icon: "logos:linux-tux", label: "Linux", color: "#FCC624" },
      { icon: "logos:ubuntu", label: "Ubuntu", color: "#E95420" },
      { icon: "logos:centos-icon", label: "CentOS", color: "#262577" },
      { icon: "logos:redhat-icon", label: "RedHat", color: "#EE0000" },
      { icon: "logos:debian", label: "Debian", color: "#A81D33" },
      { icon: "logos:fedora", label: "Fedora", color: "#294172" },
      { icon: "logos:freebsd", label: "FreeBSD", color: "#AB2B28" },
      { icon: "logos:apple", label: "macOS", color: "#000000" },
      { icon: "simple-icons:deepin", label: "Deepin", color: "#007CFF" },
      { icon: "simple-icons:openwrt", label: "OpenWrt", color: "#00B5E2" },
      { icon: "simple-icons:mikrotik", label: "RouterOS", color: "#293239" }
    ]
  },
  {
    name: "网络与安全",
    icons: [
      { icon: "simple-icons:cisco", label: "Cisco", color: "#1BA0D7" },
      {
        icon: "simple-icons:junipernetworks",
        label: "Juniper",
        color: "#84B135"
      },
      { icon: "simple-icons:f5", label: "F5", color: "#E4002B" },
      { icon: "simple-icons:fortinet", label: "Fortinet", color: "#EE3124" },
      {
        icon: "simple-icons:paloaltonetworks",
        label: "PaloAlto",
        color: "#FA582D"
      },
      { icon: "simple-icons:pfsense", label: "pfSense", color: "#212121" },
      { icon: "simple-icons:opnsense", label: "OPNsense", color: "#D94F00" },
      {
        icon: "simple-icons:wireguard",
        label: "WireGuard",
        color: "#88171A"
      },
      { icon: "simple-icons:openvpn", label: "OpenVPN", color: "#EA7E20" },
      { icon: "simple-icons:ubiquiti", label: "Ubiquiti", color: "#0559C9" },
      { icon: "simple-icons:netgear", label: "Netgear", color: "#006DB8" },
      { icon: "simple-icons:linksys", label: "Linksys", color: "#003DA5" }
    ]
  },
  {
    name: "监控与运维",
    icons: [
      { icon: "logos:zabbix", label: "Zabbix", color: "#D40000" },
      { icon: "logos:prometheus", label: "Prometheus", color: "#E6522C" },
      { icon: "logos:grafana", label: "Grafana", color: "#F46800" },
      { icon: "logos:kibana", label: "Kibana", color: "#005571" },
      { icon: "logos:logstash", label: "Logstash", color: "#005571" },
      { icon: "logos:graylog", label: "Graylog", color: "#FF3633" },
      { icon: "logos:sentry", label: "Sentry", color: "#362D59" },
      { icon: "logos:sonarqube", label: "SonarQube", color: "#4E9BCD" },
      { icon: "logos:jenkins", label: "Jenkins", color: "#D24939" },
      { icon: "logos:gitlab", label: "GitLab", color: "#FC6D26" },
      { icon: "logos:ansible", label: "Ansible", color: "#EE0000" },
      { icon: "logos:terraform", label: "Terraform", color: "#7B42BC" }
    ]
  },
  {
    name: "开发语言与框架",
    icons: [
      { icon: "logos:java", label: "Java", color: "#007396" },
      { icon: "logos:python", label: "Python", color: "#3776AB" },
      { icon: "logos:go", label: "Go", color: "#00ADD8" },
      { icon: "logos:javascript", label: "JavaScript", color: "#F7DF1E" },
      { icon: "logos:typescript", label: "TypeScript", color: "#3178C6" },
      { icon: "logos:php", label: "PHP", color: "#777BB4" },
      { icon: "logos:ruby", label: "Ruby", color: "#CC342D" },
      { icon: "logos:rust", label: "Rust", color: "#000000" },
      { icon: "logos:c-plusplus", label: "C++", color: "#00599C" },
      { icon: "logos:nodejs-icon", label: "Node.js", color: "#539E43" },
      { icon: "logos:dotnet", label: ".NET", color: "#512BD4" },
      { icon: "logos:kotlin-icon", label: "Kotlin", color: "#7F52FF" },
      { icon: "logos:swift", label: "Swift", color: "#F05138" },
      { icon: "logos:dart", label: "Dart", color: "#0175C2" },
      { icon: "logos:spring-icon", label: "Spring", color: "#6DB33F" },
      { icon: "logos:django-icon", label: "Django", color: "#092E20" },
      { icon: "logos:vue", label: "Vue", color: "#4FC08D" },
      { icon: "logos:react", label: "React", color: "#61DAFB" },
      { icon: "devicon:bash", label: "Shell", color: "#4EAA25" },
      { icon: "devicon:powershell", label: "PowerShell", color: "#5391FE" }
    ]
  },
  {
    name: "硬件",
    icons: [
      { icon: "simple-icons:intel", label: "Intel", color: "#0068B5" },
      { icon: "simple-icons:amd", label: "AMD", color: "#ED1C24" },
      { icon: "simple-icons:nvidia", label: "NVIDIA", color: "#76B900" },
      { icon: "simple-icons:arm", label: "ARM", color: "#0091BD" },
      {
        icon: "simple-icons:raspberrypi",
        label: "树莓派",
        color: "#A22846"
      },
      { icon: "simple-icons:dell", label: "Dell", color: "#007DB8" },
      { icon: "simple-icons:hp", label: "HP", color: "#0096D6" },
      { icon: "simple-icons:lenovo", label: "Lenovo", color: "#E2231A" },
      {
        icon: "simple-icons:supermicro",
        label: "Supermicro",
        color: "#78BE20"
      },
      { icon: "simple-icons:fujitsu", label: "Fujitsu", color: "#FF0000" },
      { icon: "simple-icons:hitachi", label: "Hitachi", color: "#E60027" }
    ]
  },
  {
    name: "协作与其他",
    icons: [
      { icon: "logos:git-icon", label: "Git", color: "#F05032" },
      { icon: "logos:jira", label: "Jira", color: "#0052CC" },
      { icon: "logos:confluence", label: "Confluence", color: "#172B4D" },
      { icon: "logos:slack", label: "Slack", color: "#4A154B" },
      { icon: "logos:android-icon", label: "Android", color: "#3DDC84" },
      { icon: "simple-icons:wechat", label: "微信", color: "#07C160" }
    ]
  }
];

export const MODEL_ICONS: ModelIconItem[] = MODEL_ICON_GROUPS.flatMap(
  g => g.icons
);

// ?raw 的导入在类型声明里是组件，运行时是 svg 字符串，这里按字符串处理
const RAW_ICONS: Record<string, any> = {
  "ri:server-line": RiServerLine,
  "ri:database-2-line": RiDatabase2Line,
  "ri:cloud-line": RiCloudLine,
  "ri:computer-line": RiComputerLine,
  "ri:macbook-line": RiMacbookLine,
  "ri:smartphone-line": RiSmartphoneLine,
  "ri:router-line": RiRouterLine,
  "ri:global-line": RiGlobalLine,
  "ri:wifi-line": RiWifiLine,
  "ri:hard-drive-2-line": RiHardDrive2Line,
  "ri:cpu-line": RiCpuLine,
  "ri:apps-2-line": RiApps2Line,
  "ri:instance-line": RiInstanceLine,
  "ri:box-3-line": RiBox3Line,
  "ri:stack-line": RiStackLine,
  "ri:git-branch-line": RiGitBranchLine,
  "ri:node-tree": RiNodeTree,
  "ri:terminal-box-line": RiTerminalBoxLine,
  "ri:shield-check-line": RiShieldCheckLine,
  "ri:shield-keyhole-line": RiShieldKeyholeLine,
  "ri:lock-2-line": RiLock2Line,
  "ri:printer-line": RiPrinterLine,
  "ri:camera-line": RiCameraLine,
  "ri:building-2-line": RiBuilding2Line,
  "ri:map-pin-2-line": RiMapPin2Line,
  "ri:user-3-line": RiUser3Line,
  "ri:team-line": RiTeamLine,
  "ri:briefcase-4-line": RiBriefcase4Line,
  "ri:folder-2-line": RiFolder2Line,
  "ri:file-list-3-line": RiFileList3Line,
  "ri:dashboard-line": RiDashboardLine,
  "ri:customer-service-2-line": RiCustomerService2Line,
  "logos:mysql": LogosMysql,
  "logos:postgresql": LogosPostgresql,
  "logos:mariadb-icon": LogosMariadbIcon,
  "logos:oracle": LogosOracle,
  "devicon:microsoftsqlserver": DevMssql,
  "logos:mongodb-icon": LogosMongodbIcon,
  "logos:redis": LogosRedis,
  "logos:sqlite": LogosSqlite,
  "logos:elasticsearch": LogosElasticsearch,
  "logos:cassandra": LogosCassandra,
  "logos:influxdb-icon": LogosInfluxdbIcon,
  "logos:snowflake-icon": LogosSnowflakeIcon,
  "logos:solr": LogosSolr,
  "logos:impala": LogosImpala,
  "logos:hadoop": LogosHadoop,
  "devicon:apachespark": DevSpark,
  "logos:kafka-icon": LogosKafkaIcon,
  "logos:nginx": LogosNginx,
  "logos:apache": LogosApache,
  "logos:tomcat": LogosTomcat,
  "logos:rabbitmq-icon": LogosRabbitmqIcon,
  "logos:etcd": LogosEtcd,
  "logos:kong": LogosKong,
  "logos:envoy": LogosEnvoy,
  "logos:docker-icon": LogosDockerIcon,
  "logos:kubernetes": LogosKubernetes,
  "logos:helm": LogosHelm,
  "logos:vmware": LogosVmware,
  "logos:aws": LogosAws,
  "logos:microsoft-azure": LogosAzure,
  "logos:google-cloud": LogosGoogleCloud,
  "logos:openstack-icon": LogosOpenstackIcon,
  "logos:microsoft-windows-icon": LogosWindowsIcon,
  "logos:linux-tux": LogosLinuxTux,
  "logos:ubuntu": LogosUbuntu,
  "logos:centos-icon": LogosCentosIcon,
  "logos:redhat-icon": LogosRedhatIcon,
  "logos:debian": LogosDebian,
  "logos:fedora": LogosFedora,
  "logos:freebsd": LogosFreebsd,
  "logos:apple": LogosApple,
  "logos:zabbix": LogosZabbix,
  "logos:prometheus": LogosPrometheus,
  "logos:grafana": LogosGrafana,
  "logos:kibana": LogosKibana,
  "logos:logstash": LogosLogstash,
  "logos:graylog": LogosGraylog,
  "logos:sentry": LogosSentry,
  "logos:sonarqube": LogosSonarqube,
  "logos:jenkins": LogosJenkins,
  "logos:gitlab": LogosGitlab,
  "logos:ansible": LogosAnsible,
  "logos:terraform": LogosTerraform,
  "logos:java": LogosJava,
  "logos:python": LogosPython,
  "logos:go": LogosGo,
  "logos:javascript": LogosJavascript,
  "logos:typescript": LogosTypescript,
  "logos:php": LogosPhp,
  "logos:ruby": LogosRuby,
  "logos:rust": LogosRust,
  "logos:c-plusplus": LogosCplusplus,
  "logos:nodejs-icon": LogosNodejsIcon,
  "logos:dotnet": LogosDotnet,
  "logos:kotlin-icon": LogosKotlinIcon,
  "logos:swift": LogosSwift,
  "logos:dart": LogosDart,
  "logos:spring-icon": LogosSpringIcon,
  "logos:django-icon": LogosDjangoIcon,
  "logos:vue": LogosVue,
  "logos:react": LogosReact,
  "devicon:bash": DevBash,
  "devicon:powershell": DevPowershell,
  "logos:git-icon": LogosGitIcon,
  "logos:jira": LogosJira,
  "logos:confluence": LogosConfluence,
  "logos:slack": LogosSlack,
  "logos:android-icon": LogosAndroidIcon,
  "simple-icons:clickhouse": SiClickhouse,
  "simple-icons:consul": SiConsul,
  "simple-icons:vault": SiVault,
  "simple-icons:proxmox": SiProxmox,
  "simple-icons:qemu": SiQemu,
  "simple-icons:virtualbox": SiVirtualbox,
  "simple-icons:linuxcontainers": SiLinuxcontainers,
  "simple-icons:alibabacloud": SiAlibabacloud,
  "simple-icons:huawei": SiHuawei,
  "simple-icons:nutanix": SiNutanix,
  "simple-icons:bytedance": SiBytedance,
  "simple-icons:deepin": SiDeepin,
  "simple-icons:openwrt": SiOpenwrt,
  "simple-icons:mikrotik": SiMikrotik,
  "simple-icons:cisco": SiCisco,
  "simple-icons:junipernetworks": SiJunipernetworks,
  "simple-icons:f5": SiF5,
  "simple-icons:fortinet": SiFortinet,
  "simple-icons:paloaltonetworks": SiPaloaltonetworks,
  "simple-icons:pfsense": SiPfsense,
  "simple-icons:opnsense": SiOpnsense,
  "simple-icons:wireguard": SiWireguard,
  "simple-icons:openvpn": SiOpenvpn,
  "simple-icons:ubiquiti": SiUbiquiti,
  "simple-icons:netgear": SiNetgear,
  "simple-icons:linksys": SiLinksys,
  "simple-icons:wechat": SiWechat,
  "simple-icons:intel": SiIntel,
  "simple-icons:amd": SiAmd,
  "simple-icons:nvidia": SiNvidia,
  "simple-icons:arm": SiArm,
  "simple-icons:raspberrypi": SiRaspberrypi,
  "simple-icons:dell": SiDell,
  "simple-icons:hp": SiHp,
  "simple-icons:lenovo": SiLenovo,
  "simple-icons:supermicro": SiSupermicro,
  "simple-icons:fujitsu": SiFujitsu,
  "simple-icons:hitachi": SiHitachi
};

// 注册到 iconify 本地缓存，离线可渲染
Object.entries(RAW_ICONS).forEach(([name, raw]) => {
  addIcon(name, getSvgInfo(raw as string));
});

/** 未收录图标使用的默认颜色 */
export const DEFAULT_MODEL_ICON_COLOR = "#3b82f6";

export function modelIconColor(icon?: string | null) {
  return (
    MODEL_ICONS.find(i => i.icon === icon)?.color ?? DEFAULT_MODEL_ICON_COLOR
  );
}

export function modelIconLabel(icon?: string | null) {
  return MODEL_ICONS.find(i => i.icon === icon)?.label ?? "";
}

/** 图谱节点用的组合 svg data-uri：圆形底 + 图标（单色图标白色化，多色品牌图标白底原色） */
export function modelNodeSvgUri(
  icon?: string | null,
  fallbackText = ""
): string {
  const color = modelIconColor(icon);
  const raw = RAW_ICONS[icon ?? ""];
  let inner: string;
  if (raw) {
    const s = String(raw);
    const vb = s.match(/viewBox="([^"]+)"/)?.[1] ?? "0 0 24 24";
    let body = s.replace(/^[\s\S]*?>/, "").replace(/<\/svg>\s*$/, "");
    const mono = body.includes("currentColor");
    if (mono) body = body.replace(/currentColor/g, "#ffffff");
    // 单色：彩色圆底 + 白图标；多色：白底 + 彩色描边环 + 原色图标
    inner = mono
      ? `<circle cx="32" cy="32" r="30" fill="${color}"/>` +
        `<svg x="17" y="17" width="30" height="30" viewBox="${vb}">${body}</svg>`
      : `<circle cx="32" cy="32" r="30" fill="#ffffff"/>` +
        `<circle cx="32" cy="32" r="30" fill="none" stroke="${color}" stroke-opacity="0.35" stroke-width="2"/>` +
        `<svg x="16" y="16" width="32" height="32" viewBox="${vb}">${body}</svg>`;
  } else {
    // 未收录的图标：彩底白字取模型名首字
    const ch = (fallbackText || "?").slice(0, 1);
    inner =
      `<circle cx="32" cy="32" r="30" fill="${color}"/>` +
      `<text x="32" y="42" font-size="26" font-family="sans-serif" font-weight="600" fill="#ffffff" text-anchor="middle">${ch}</text>`;
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">${inner}</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}
