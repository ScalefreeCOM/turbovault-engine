"""Refresh DB templates that still hold the unedited 0.28 stage model.

The bundled stage template now names the dbt source as the project's sources
declare it (``SourceSystem.dbt_source_name``, spec D48), in ``source_model``
and in a prejoin's ``src_name``; the lowercased system name was written.

DB templates take precedence over the bundled files, so a workspace seeded
before this change would keep the old stage. As in ``0035``, a template field
is refreshed only when its content is byte-identical (line endings aside) to
the bundled version it replaces, i.e. the user never edited it. Copies of
older bundled versions are refreshed by the earlier refresh migrations, which
read the bundled files as they are when they run.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

# (framework, entity_type, template_type) -> sha256 of the bundled content,
# CRLF normalised to LF: the stage model of 0035 (#262).
BUNDLED_HASHES: dict[tuple[str, str, str], frozenset[str]] = {
    ("dbt", "stage", "sql"): frozenset(
        {"9e09ebb3d4beb3a5fe49e4e65612a42be4b995d5cfeb50eba58516fffe7395da"}
    ),
}


def refresh_bundled_templates(apps: Any, schema_editor: Any) -> None:
    """Replace unedited copies of the previous stage model with the current bundle."""
    from engine.services.generation.template_resolver import bundled_templates

    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash

    model_template = apps.get_model("engine", "ModelTemplate")
    field_by_type = {"sql": "sql_template_content", "yaml": "yaml_template_content"}

    refreshed = 0
    for template in bundled_templates("dbt"):
        superseded = BUNDLED_HASHES.get(
            ("dbt", template.entity_type, template.template_type)
        )
        if not superseded:
            continue
        field_name = field_by_type[template.template_type]
        current = template.path.read_text(encoding="utf-8")
        for row in model_template.objects.filter(
            framework="dbt", entity_type=template.entity_type
        ):
            if content_hash(getattr(row, field_name)) in superseded:
                setattr(row, field_name, current)
                row.save(update_fields=[field_name])
                refreshed += 1
    if refreshed:
        logger.info("Refreshed %d unedited bundled template field(s)", refreshed)


class Migration(migrations.Migration):
    dependencies = [
        ("engine", "0036_dbt_sources"),
    ]

    operations = [
        migrations.RunPython(
            refresh_bundled_templates, reverse_code=migrations.RunPython.noop
        ),
    ]
