from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.users.urls")),
    path("api/cmdb/", include("apps.cmdb.urls")),
    path("api/cicd/", include("apps.cicd.urls")),
    path("api/notify/", include("apps.notify.urls")),
    path("api/workflow/", include("apps.workflow.urls")),
    path("api/ticket/", include("apps.ticket.urls")),
    path("api/secret/", include("apps.secret.urls")),
    path("api/task/", include("apps.task.urls")),
    path("api/monitor/", include("apps.monitor.urls")),
    path("api/assistant/", include("apps.assistant.urls")),
]

if settings.DEBUG:
    # uvicorn 不负责静态文件，开发环境用 staticfiles 视图补齐 admin 样式
    urlpatterns += staticfiles_urlpatterns()
