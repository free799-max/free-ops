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
    // 通用 Worker 轮转订阅全部工作池，共享并发上限
    {
      name: 'free-ops-worker',
      script: '/usr/bin/bash',
      args: ['-c', 'exec .venv/bin/python -u manage.py task_worker --concurrency 4 --poll 2 --worker-id "$(hostname)-worker"'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      // 给执行中的任务留出收尾时间，异常退出后允许跨过 45 秒的节点心跳窗口。
      kill_timeout: 30000,
      restart_delay: 5000,
      max_restarts: 20,
      watch: false,
      max_memory_restart: '1G',
      error_file: './logs/pm2-worker-error.log',
      out_file: './logs/pm2-worker-out.log',
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      merge_logs: true
    },
    // 统一调度模板、CMDB 数据源、监控告警和 Jenkins 日志
    {
      name: 'free-ops-scheduler',
      script: '/usr/bin/bash',
      args: ['-c', 'exec .venv/bin/python -u manage.py run_schedules --interval 5'],
      cwd: '/home/free/code/free-ops/backend',
      interpreter: 'none',
      autorestart: true,
      watch: false,
      max_memory_restart: '300M',
      error_file: './logs/pm2-scheduler-error.log',
      out_file: './logs/pm2-scheduler-out.log',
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
    }
  ].filter(app => !['free-ops-workflow-worker', 'free-ops-ticket-worker'].includes(app.name)
    || process.env.FREE_OPS_EXTRA_WORKERS === '1')
}
