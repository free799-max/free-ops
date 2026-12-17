from django.contrib import admin

from .models import (
    FormDefinition,
    ProcessInstance,
    UserGroup,
    WorkflowCategory,
    WorkflowDefinition,
    WorkflowTask,
)

admin.site.register(WorkflowCategory)
admin.site.register(FormDefinition)
admin.site.register(WorkflowDefinition)
admin.site.register(UserGroup)
admin.site.register(ProcessInstance)
admin.site.register(WorkflowTask)
