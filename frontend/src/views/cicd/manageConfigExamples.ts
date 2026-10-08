export const SYSTEMD_CONFIG_EXAMPLE = `# systemd unit 配置，发布时写入 /etc/systemd/system/\${APP_NAME}.service
# 支持 \${...} 占位符（如 \${APP_NAME}），渲染时自动替换为实际值
[Unit]
# 服务描述，systemctl status 中展示
Description=\${APP_NAME} service
# 网络就绪后再启动
After=network.target

[Service]
# 运行账号，按服务器实际用户调整
User=root
# 应用发布目录（与发布路径一致）
WorkingDirectory=/opt/apps/\${SYSTEM}
# 启动命令，按实际产物调整
ExecStart=/usr/bin/java -jar app.jar --server.port=\${APP_PORT}
# 异常退出自动重启
Restart=on-failure
RestartSec=5
# 注入环境变量
Environment=APP_ENV=\${ENV}

[Install]
WantedBy=multi-user.target`;

export const SUPERVISOR_CONFIG_EXAMPLE = `; supervisor 程序配置，发布时写入 /etc/supervisor/conf.d/\${APP_NAME}.conf
; 支持 \${...} 占位符（如 \${APP_NAME}），渲染时自动替换为实际值
[program:\${APP_NAME}]
; 应用发布目录（与发布路径一致）
directory=/opt/apps/\${SYSTEM}
; 启动命令，按实际产物调整
command=/usr/bin/java -jar app.jar --server.port=\${APP_PORT}
; 跟随 supervisord 启动、异常退出自动重启
autostart=true
autorestart=true
startsecs=10
stopwaitsecs=10
; 日志输出
redirect_stderr=true
stdout_logfile=/var/log/\${APP_NAME}.log
; 注入环境变量
environment=APP_ENV="\${ENV}"`;

export function manageConfigExample(manageType: string) {
  return manageType === "supervisor"
    ? SUPERVISOR_CONFIG_EXAMPLE
    : SYSTEMD_CONFIG_EXAMPLE;
}

export function manageConfigHint(manageType: string) {
  return manageType === "supervisor"
    ? "supervisor 配置，发布时写入 /etc/supervisor/conf.d/，支持 ${VAR} 占位符"
    : "systemd unit 配置，发布时写入 /etc/systemd/system/，支持 ${VAR} 占位符";
}

export function manageConfigPlaceholder(manageType: string) {
  return manageType === "supervisor"
    ? "请输入 supervisor 配置，可点右上角「填入示例」生成模板"
    : "请输入 systemd unit 配置，可点右上角「填入示例」生成模板";
}

export function manageConfigLangLabel(manageType: string) {
  return manageType === "supervisor" ? "SUPERVISOR" : "SYSTEMD UNIT";
}
