from django.contrib import admin

from .models import ApiKey, Role, User

admin.site.register(User)
admin.site.register(Role)


@admin.register(ApiKey)
class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "prefix", "is_active", "expires_at", "last_used_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "prefix", "user__username"]
    readonly_fields = ["prefix", "key_hash", "last_used_at", "created_at"]
