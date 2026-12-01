"""Source systems are identified by their name, not by their schema.

Until now a project had one source system per schema (and database). A dbt
project often reads several systems from one schema, one dbt source each, so
a system is now unique by its name in the project and several may share a
schema.

Names were not unique before. Before the constraint is added, every system
whose name another system of its project already has is renamed to
``<name> (<schema>)`` (``<name> (<schema>) 2``, ... if that is taken too),
keeping the oldest one's name.
"""

from __future__ import annotations

from typing import Any

from django.db import migrations, models


def rename_duplicate_names(apps: Any, schema_editor: Any) -> None:
    source_system = apps.get_model("engine", "SourceSystem")
    systems = list(source_system.objects.order_by("project_id", "created_at", "pk"))
    # Every name a project's systems have: a new one is none of them
    taken: dict[Any, set[str]] = {}
    for system in systems:
        taken.setdefault(system.project_id, set()).add(system.name)
    kept: dict[Any, set[str]] = {}
    for system in systems:
        seen = kept.setdefault(system.project_id, set())
        if system.name not in seen:
            seen.add(system.name)
            continue
        names = taken[system.project_id]
        base = f"{system.name} ({system.schema_name})"
        name, number = base, 2
        while name in names:
            name = f"{base} {number}"
            number += 1
        system.name = name
        system.save(update_fields=["name"])
        names.add(name)


class Migration(migrations.Migration):
    dependencies = [
        ("engine", "0029_refresh_templates_tests_switch"),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="sourcesystem",
            unique_together=set(),
        ),
        migrations.RunPython(
            rename_duplicate_names, reverse_code=migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="sourcesystem",
            constraint=models.UniqueConstraint(
                fields=("project", "name"), name="source_system_name_per_project"
            ),
        ),
    ]
