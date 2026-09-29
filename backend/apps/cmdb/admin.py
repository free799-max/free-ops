from django.contrib import admin

from .models import (
    AssetInstance,
    AssetModel,
    FieldPermission,
    InstanceRelation,
    InstanceValue,
    ModelField,
    ModelGroup,
    ModelPermission,
    ModelRelation,
    ModelRelationBinding,
    ModelSubscription,
)

admin.site.register(ModelGroup)
admin.site.register(AssetModel)
admin.site.register(ModelField)
admin.site.register(ModelRelation)


@admin.register(ModelRelationBinding)
class ModelRelationBindingAdmin(admin.ModelAdmin):
    list_display = ["relation", "source_model", "target_model", "cardinality"]
    list_filter = ["cardinality", "relation"]


admin.site.register(AssetInstance)
admin.site.register(InstanceValue)
admin.site.register(InstanceRelation)
admin.site.register(ModelSubscription)
admin.site.register(ModelPermission)
admin.site.register(FieldPermission)
