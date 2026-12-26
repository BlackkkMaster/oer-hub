from django.db import migrations, models

from catalog.ordering import natural_key


def backfill(apps, schema_editor):
    materials = apps.get_model("catalog", "Material").objects.using(
        schema_editor.connection.alias
    )
    last_pk = 0
    while batch := list(
        materials.filter(pk__gt=last_pk).only("pk", "title").order_by("pk")[:500]
    ):
        for material in batch:
            material.title_sort = natural_key(material.title)
        materials.bulk_update(batch, ["title_sort"])
        last_pk = batch[-1].pk


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0006_material_deleted_at_material_downloads_count_and_more"),
    ]
    operations = [
        migrations.AddField(
            model_name="material",
            name="title_sort",
            field=models.TextField(default="", editable=False),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
