import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def credit_original_uploaders(apps, schema_editor):
    Material = apps.get_model("catalog", "Material")
    MaterialVersion = apps.get_model("catalog", "MaterialVersion")
    for material in Material.objects.exclude(created_by__isnull=True).iterator():
        first_version = (
            MaterialVersion.objects.filter(material_id=material.pk)
            .order_by("created_at", "id")
            .first()
        )
        if first_version:
            MaterialVersion.objects.filter(pk=first_version.pk).update(
                created_by_id=material.created_by_id
            )


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0003_material_search_terms"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="materialversion",
            name="created_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="created_material_versions",
                to=settings.AUTH_USER_MODEL,
                verbose_name="автор версии",
            ),
        ),
        migrations.RunPython(credit_original_uploaders, migrations.RunPython.noop),
    ]
