"""Refresh DB templates that still hold the unedited 0.25.0 model YAML.

The bundled model YAML templates now write their tests only when the project
generates tests (the ``generate_tests`` setting, which they ignored before),
and a Satellite's v1 view has no tests of its own: it repeats its v0 table,
whose tests cover the same rows.

DB templates take precedence over the bundled files, so a workspace seeded
before this change would keep writing every test. Copies of older bundled
versions are refreshed by ``0020``, ``0027`` and ``0028``, which read the
bundled files as they are when they run and so already land on these
templates. This one covers copies of 0.25.0's bundled version (commit
8dfe65d). As there, a template field is refreshed only when its content is
byte-identical (line endings aside) to that version, i.e. the user never
edited it.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

# (framework, entity_type, template_type) -> sha256 of 0.25.0's bundled
# content (commit 8dfe65d), with CRLF normalised to LF. Generated from git;
# only the templates this change touches.
BUNDLED_0_25_0_HASHES: dict[tuple[str, str, str], frozenset[str]] = {
    ("dbt", "hub_reference", "yaml"): frozenset(
        {"1e476232b3788fb567d338849c1c0c2e4ed53602aa5d10746e91cf81fc9cf35f"}
    ),
    ("dbt", "hub_standard", "yaml"): frozenset(
        {"6ac91846d34293b22a9804bd851ee9bad7ee9f0f410f8ca116262c66eba7060f"}
    ),
    ("dbt", "link_non_historized", "yaml"): frozenset(
        {"81b3cf674f853dd6357c01b10a4618583b760f83b583cd1354af56dac90e7a34"}
    ),
    ("dbt", "link_standard", "yaml"): frozenset(
        {"6ea541c12b4a168d7721244c3a0499c60d16e0b4b4ccd4a9b106e163105069aa"}
    ),
    ("dbt", "pit", "yaml"): frozenset(
        {"18cd4e8f096aa39d4473fedd475e01b77736424554a8b91e50e643a7943b0fb5"}
    ),
    ("dbt", "satellite_effectivity", "yaml"): frozenset(
        {"ad3f39c279f402b65970a9c006b55b5999a9e3a5c8119ae6371a931fad9f3b45"}
    ),
    ("dbt", "satellite_multi_active", "yaml"): frozenset(
        {"d446f6a54dbd05e8c20148fb44bd5c1b47b7eaf54523c20acb5dc9bcbcb0736a"}
    ),
    ("dbt", "satellite_non_historized", "yaml"): frozenset(
        {"739fc5f001fe0eb99fe39b7dc0df50a7df1e26c968d7c154a154fda875aadceb"}
    ),
    ("dbt", "satellite_record_tracking", "yaml"): frozenset(
        {"9806c7a0fa04caafe6315d3a9cd32a08c7da803d4b4b7e81b6a6584e3607c106"}
    ),
    ("dbt", "satellite_reference", "yaml"): frozenset(
        {"290ceb15c976a75d3355886e08b374d1c48980578c792af0983c7854636b095a"}
    ),
    ("dbt", "satellite_standard", "yaml"): frozenset(
        {"6085a8f6c6f45b1d71186a507108cda01eadee011f813b9b027c22c45ffb7f6a"}
    ),
    ("dbt", "satellite_v1", "yaml"): frozenset(
        {"a1cf45aab83de653082c6c4c36f48382666e6f89ad79d59c5af3f4ece86ebabe"}
    ),
    ("dbt", "snapshot_control_v0", "yaml"): frozenset(
        {"d8bfaa8f1448edd37d3aefe6e57365f4c239778cd75727fa0aad87b01ee5d9af"}
    ),
    ("dbt", "snapshot_control_v1", "yaml"): frozenset(
        {"9d707ea2ae545173c198834159020c15a5ede772df8e9000846ddd4ce8cb2a8d"}
    ),
}


def refresh_bundled_templates(apps: Any, schema_editor: Any) -> None:
    """Replace unedited copies of 0.25.0's model YAML with the current bundle."""
    # Imported here: the bundled files are read as they are when the
    # migration runs, so an old workspace always lands on the current ones.
    from engine.services.generation.template_resolver import bundled_templates

    # Module names starting with a digit can't be imported with `import`.
    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash

    model_template = apps.get_model("engine", "ModelTemplate")
    field_by_type = {"sql": "sql_template_content", "yaml": "yaml_template_content"}

    refreshed = 0
    for template in bundled_templates("dbt"):
        superseded = BUNDLED_0_25_0_HASHES.get(
            ("dbt", template.entity_type, template.template_type)
        )
        if not superseded:
            continue
        field_name = field_by_type[template.template_type]
        current = template.path.read_text(encoding="utf-8")
        rows = model_template.objects.filter(
            framework="dbt", entity_type=template.entity_type
        )
        for row in rows:
            if content_hash(getattr(row, field_name)) in superseded:
                setattr(row, field_name, current)
                row.save(update_fields=[field_name])
                refreshed += 1
    if refreshed:
        logger.info("Refreshed %d unedited bundled template field(s)", refreshed)


class Migration(migrations.Migration):
    dependencies = [
        ("engine", "0028_refresh_templates_safe_names"),
    ]

    operations = [
        migrations.RunPython(
            refresh_bundled_templates, reverse_code=migrations.RunPython.noop
        ),
    ]
