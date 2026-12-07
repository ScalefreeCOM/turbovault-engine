"""Refresh DB templates that still hold the unedited 0.25/0.26 Hub models.

The bundled Hub and Reference Hub templates now write a source's
``bk_columns`` (``ref_keys``) only where its stage names the keys differently
from the Hub: datavault4dbt takes the Hub's ``business_keys`` (``ref_keys``)
for a source that names none, so the generated models stopped repeating them.

DB templates take precedence over the bundled files, so a workspace seeded
before this change would keep repeating the keys. As in ``0029``, a template
field is refreshed only when its content is byte-identical (line endings
aside) to the bundled 0.25.0 / 0.26.0 version, i.e. the user never edited it.
Copies of older bundled versions are refreshed by ``0020``, ``0027`` and
``0028``, which read the bundled files as they are when they run.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

# (framework, entity_type, template_type) -> sha256 of the bundled content in
# 0.25.0 and 0.26.0 (the same in both), CRLF normalised to LF.
BUNDLED_HASHES: dict[tuple[str, str, str], frozenset[str]] = {
    ("dbt", "hub_standard", "sql"): frozenset(
        {"5bb764866b124e213d8c966a20e3eb8fb52cd6d5e2d90526b85cdb1bb99702e5"}
    ),
    ("dbt", "hub_reference", "sql"): frozenset(
        {"576650683400c0bd1fc8df3699629bb1de03bf6f235fe112abf268500af326a9"}
    ),
}


def refresh_bundled_templates(apps: Any, schema_editor: Any) -> None:
    """Replace unedited copies of the previous Hub models with the current bundle."""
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
        ("engine", "0031_source_table_generate_stage_and_reads"),
    ]

    operations = [
        migrations.RunPython(
            refresh_bundled_templates, reverse_code=migrations.RunPython.noop
        ),
    ]
