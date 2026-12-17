from django.db import migrations, models


def index_existing_materials(apps, schema_editor):
    from catalog.search_terms import indexed_terms

    Material = apps.get_model("catalog", "Material")
    for material in Material.objects.iterator():
        material.search_terms = indexed_terms(
            material.title, material.description, material.search_text
        )
        material.save(update_fields=["search_terms"])


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0002_tag_material_search_text_material_tags"),
    ]

    operations = [
        migrations.AddField(
            model_name="material",
            name="search_terms",
            field=models.TextField(
                blank=True, editable=False, verbose_name="словоформы для поиска"
            ),
        ),
        migrations.RunPython(index_existing_materials, migrations.RunPython.noop),
    ]
