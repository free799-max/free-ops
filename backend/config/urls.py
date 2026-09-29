from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.users.urls")),
    path("api/cmdb/", include("apps.cmdb.urls")),
    path("api/cicd/", include("apps.cicd.urls")),
]
