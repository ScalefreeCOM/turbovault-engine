"""Refresh DB templates that still hold the unedited 0.28 satellite and link models.

- The standard satellite model writes a payload column in the identifier quotes
  its ``SatelliteColumn.payload_quoting`` names (``[from]``, spec D49):
  datavault4dbt's ``sat_v0`` writes its payload as given.
- The YAML of links and satellites gets relationships tests: a link's foreign
  hash keys on their hubs, a satellite's parent hash key (a reference
  satellite's reference keys) on its parent, with the arguments placed as
  ``output.test_arguments`` says.

DB templates take precedence over the bundled files, so a workspace seeded
before this change would keep the old ones. As in ``0035`` and ``0037``, a
template field is refreshed only when its content is byte-identical (line
endings aside) to the bundled version it replaces, i.e. the user never edited
it.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

# (framework, entity_type, template_type) -> sha256 of the bundled content,
# CRLF normalised to LF: the versions of 0.28 (#264).
BUNDLED_HASHES: dict[tuple[str, str, str], frozenset[str]] = {
    ("dbt", "link_non_historized", "yaml"): frozenset(
        {"623e7a47abbff6652b9363ebbf84e6a31f3f215ce5574bc5bf33e3962b0db1cc"}
    ),
    ("dbt", "link_standard", "yaml"): frozenset(
        {"1003f8b106809848c1a50c0082aafea87595ee350bc4b59f7bae53be49aa57d2"}
    ),
    ("dbt", "satellite_effectivity", "yaml"): frozenset(
        {"a825cb28136637db4a9ec853bb91015973327857571e7a2dc024f25d51ca3e50"}
    ),
    ("dbt", "satellite_multi_active", "yaml"): frozenset(
        {"7a61cdbe7d328bc25764c104c050bee5861b15eb9a7614a71d79b351c320a596"}
    ),
    ("dbt", "satellite_non_historized", "yaml"): frozenset(
        {"d781897573248ec0712d558029835bfd4aa5ccf9934ed8e1e75ae5e1d7fae79a"}
    ),
    ("dbt", "satellite_record_tracking", "yaml"): frozenset(
        {"b2cf12ae65633052126374c2a44aff9f5c30304d779a77f3bec93b08f51b6b98"}
    ),
    ("dbt", "satellite_reference", "yaml"): frozenset(
        {"24a90331649f678b351ce225f8fcc785b120ef4708daefdaf045e7eee758bbc3"}
    ),
    ("dbt", "satellite_standard", "sql"): frozenset(
        {"1d389f683300efe7189bfbfe520b0b623471864abeb8809e1dd61fd60a3c6e64"}
    ),
    ("dbt", "satellite_standard", "yaml"): frozenset(
        {"e745b80f4569b1c95449f32ab3d3a4ed6d8b962e3d4d1c89e87fc598d0d57980"}
    ),
}


def refresh_bundled_templates(apps: Any, schema_editor: Any) -> None:
    """Replace unedited copies of the previous models with the current bundle."""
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
        ("engine", "0038_satellite_payload_quoting"),
    ]

    operations = [
        migrations.RunPython(
            refresh_bundled_templates, reverse_code=migrations.RunPython.noop
        ),
    ]
