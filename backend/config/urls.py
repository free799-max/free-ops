from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.users.urls")),
    path("api/cmdb/", include("apps.cmdb.urls")),
    path("api/cicd/", include("apps.cicd.urls")),
    path("api/notify/", include("apps.notify.urls")),
    path("api/ticket/", include("apps.ticket.urls")),
    path("api/task/", include("apps.task.urls")),
    path("api/secret/", include("apps.secret.urls")),
]
