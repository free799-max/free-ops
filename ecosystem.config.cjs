// free-ops 开发环境 PM2 配置
// 后端 Django :8010，前端 Vite :8848（/api 代理到 8010）
// 参考 comic-manage 的做法：绕开 pnpm，解释器和入口钉死到 nvm v24 那套 node
module.exports = {
  apps: [
    {
      name: 'free-ops-backend',
      script: '/usr/bin/bash',
      args: ['-c', '.venv/bin/python manage.py runserver 0.0.0.0:8010 --noreload'],
      cwd: '/home/code/free-ops/backend',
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
      interpreter: '/root/.nvm/versions/node/v24.18.0/bin/node',
      cwd: '/home/code/free-ops/frontend',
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
    }
  ]
}
