// free-ops 开发环境 PM2 配置
// 后端 Django :8010，前端 Vite :8848（/api 代理到 8010）
// 参考 comic-manage 的做法：绕开 pnpm，解释器和入口钉死到 nvm v24 那套 node
module.exports = {
  apps: [
    {
      name: 'free-ops-backend',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/uvicorn config.asgi:application --host 0.0.0.0 --port 8010'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: ['./apps', './config'],
      ignore_watch: ['**/__pycache__', '*.pyc'],
      watch_delay: 1000,
      max_memory_restart: '500M',
      // 环境变量统一走 backend/.env（由 settings.py 的 dotenv 加载），此处不再注入
      error_file: './logs/pm2-backend-error.log',
      out_file: './logs/pm2-backend-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    {
      name: 'free-ops-frontend',
      script: 'node_modules/vite/bin/vite.js',
      interpreter: '/home/free/.nvm/versions/node/v24.22.1/bin/node',
      cwd: '/home/free/code/free-ops/frontend',
      autorestart: true,
      watch: false,
      max_memory_restart: '2G',
      env: {
        NODE_ENV: 'development',
        NODE_OPTIONS: '--max-old-space-size=4096'
      },
      error_file: './logs/pm2-frontend-error.log',
      out_file: './logs/pm2-frontend-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 持续归档 Jenkins 发布日志，无需用户打开发布详情
    {
      name: 'free-ops-release-log-worker',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py release_log_worker --interval 5'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '500M',
      error_file: './logs/pm2-release-log-worker-error.log',
      out_file: './logs/pm2-release-log-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // CMDB 资产同步队列与定时调度
    {
      name: 'free-ops-cmdb-sync-worker',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py cmdb_sync_worker --interval 5'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '500M',
      error_file: './logs/pm2-cmdb-sync-worker-error.log',
      out_file: './logs/pm2-cmdb-sync-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 任务执行进程：从数据库队列领取任务并执行（Ansible/Terraform/Helm）
    {
      name: 'free-ops-task-worker',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py task_worker --poll 3 --lease 120'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      error_file: './logs/pm2-task-worker-error.log',
      out_file: './logs/pm2-task-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 定时任务扫描：把到期的 cron 计划转成待执行任务
    {
      name: 'free-ops-task-schedules',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py run_schedules --interval 30'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '300M',
      error_file: './logs/pm2-task-schedules-error.log',
      out_file: './logs/pm2-task-schedules-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 工作流 Worker：处理审批事件队列、超时提醒和延迟节点
    {
      name: 'free-ops-workflow-worker',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py workflow_worker --interval 2'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '300M',
      error_file: './logs/pm2-workflow-worker-error.log',
      out_file: './logs/pm2-workflow-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 工单 Worker：扫描 SLA 超时并触发升级
    {
      name: 'free-ops-ticket-worker',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py ticket_worker --interval 30'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '300M',
      error_file: './logs/pm2-ticket-worker-error.log',
      out_file: './logs/pm2-ticket-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 监控 Worker：刷新监控对象状态、求值告警规则并发送通知
    {
      name: 'free-ops-monitor-worker',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python -u manage.py monitor_worker --interval 30'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '500M',
      error_file: './logs/pm2-monitor-worker-error.log',
      out_file: './logs/pm2-monitor-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    }
  ]
}
