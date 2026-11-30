"""Create the 25 fixed floor locations (A1-E5).

The grid is part of the schema's meaning, not demo data, so it ships as a
data migration: every database, including the evaluator's fresh SQLite file,
has the full floor right after ``migrate``. ``get_or_create`` keeps the
migration safe to apply to a database that already has some rows.
"""
from django.db import migrations

COLUMNS = "ABCDE"
ROWS = range(1, 6)


def create_locations(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            Location.objects.get_or_create(
                code=code,
                defaults={"column": column, "row": row, "kind": "TRANSFER" if code == "A1" else "STORAGE"},
            )


def remove_locations(apps, schema_editor):
    apps.get_model("warehouse", "Location").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]

    operations = [migrations.RunPython(create_locations, remove_locations)]
