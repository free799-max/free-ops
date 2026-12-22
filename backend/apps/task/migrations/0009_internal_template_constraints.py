from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task", "0008_shared_internal_template")]

    operations = [
        migrations.AddConstraint(
            model_name='tasktemplate',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('engine', 'internal'), ('repository__isnull', True)), models.Q(('engine__in', ['ansible', 'terraform']), ('repository__isnull', False)), _connector='OR'), name='task_template_engine_source'),
        ),
        migrations.AddConstraint(
            model_name='tasktemplate',
            constraint=models.UniqueConstraint(condition=models.Q(('engine', 'internal')), fields=('engine',), name='one_internal_task_template'),
        ),
        migrations.RemoveField(
            model_name='tasktemplate',
            name='sync_source',
        ),
    ]
