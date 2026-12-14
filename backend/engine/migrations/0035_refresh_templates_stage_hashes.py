"""Refresh DB templates that still hold the unedited 0.24–0.27 stage model.

The bundled stage template now writes the hash columns a stage keeps for dbt
models outside TurboVault (``kept_hashed_columns``) and a correct
``multi_active_config``: every multi-active key column (only the first was
written) and the multi-active satellite's parent hash key as the main hash key
(the stage's first hash key was written).

DB templates take precedence over the bundled files, so a workspace seeded
before this change would keep the old stage. As in ``0032``, a template field
is refreshed only when its content is byte-identical (line endings aside) to a
bundled version, i.e. the user never edited it. Copies of older bundled
versions are refreshed by ``0020``, ``0027`` and ``0028``, which read the
bundled files as they are when they run.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

# (framework, entity_type, template_type) -> sha256 of the bundled content,
# CRLF normalised to LF: 0.24.0, and 0.25.0 to 0.27.0 (the same in all three).
BUNDLED_HASHES: dict[tuple[str, str, str], frozenset[str]] = {
    ("dbt", "stage", "sql"): frozenset(
        {
            "95f12a4b7f9625e12ab5668bbb5f0d8ff89761e87438f81607d2cb9bc0d14166",
            "cc908fed6d9e17174f55b70d02973da66b1db770128b01e8484dabb0d83885c1",
        }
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
        ("engine", "0034_stage_fidelity"),
    ]

    operations = [
        migrations.RunPython(
            refresh_bundled_templates, reverse_code=migrations.RunPython.noop
        ),
    ]
