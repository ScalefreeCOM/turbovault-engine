"""Generating into a dbt project keeps the model files TurboVault would only
reformat (setting keep_unchanged_files, spec D53).

A file is kept where it builds what TurboVault generates: one call of the
same datavault4dbt macro with the same parameters (yaml_metadata resolved,
the macro's defaults applied), the same config() arguments, and no SQL of
its own. Anything else is replaced, as without the setting.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.imports.dbt.test_dbt_mapping import import_shop, shop

pytestmark = pytest.mark.django_db

GENERATED = """{{ config(
    materialized='view',
    schema='rdv',
    tags=['satellite', 'raw_vault']
) }}

{%- set yaml_metadata -%}
source_model: stg__crm__customer
parent_hashkey: hk_customer_h
src_hashdiff:
    source_column: hd_customer_s
    alias: hashdiff
src_payload:
    - NAME_UPPER
    - EMAIL
{%- endset -%}

{{ datavault4dbt.sat_v0(yaml_metadata=yaml_metadata) }}
"""
# The same call, written by hand: named arguments, the default disable_hwm,
# a list of one written as its item, a comment
BY_HAND = """-- The customer's attributes
{{ config(tags=["satellite", "raw_vault"], materialized="view", schema="rdv") }}
{{ datavault4dbt.sat_v0(
    source_model=['stg__crm__customer'],
    parent_hashkey='hk_customer_h',
    src_hashdiff={'source_column': 'hd_customer_s', 'alias': 'hashdiff'},
    src_payload=['NAME_UPPER', 'EMAIL'],
    disable_hwm=false,
) }}
"""


def _same(existing: str, generated: str = GENERATED) -> bool:
    from engine.services.imports.dbt.compare import same_model

    return same_model(existing, generated)


def test_the_same_call_in_another_format_builds_the_same():
    assert _same(BY_HAND)
    assert _same(GENERATED)


@pytest.mark.parametrize(
    "change",
    [
        # Another parameter value
        ("'EMAIL']", "'EMAIL', 'PHONE']"),
        # A default turned off
        ("disable_hwm=false", "disable_hwm=true"),
        # Another config()
        ('materialized="view"', 'materialized="incremental"'),
        # SQL of its own around the call
        ("{{ datavault4dbt", "select * from ({{ datavault4dbt"),
        # Another macro
        ("sat_v0(", "ma_sat_v0("),
    ],
)
def test_a_file_building_something_else_differs(change):
    old, new = change
    assert old in BY_HAND
    assert not _same(BY_HAND.replace(old, new))


def test_a_file_with_sql_only_incremental_runs_render_differs():
    assert not _same(BY_HAND + "{% if is_incremental() %} where 1 = 1 {% endif %}\n")


def _generate(project, root: Path, keep: bool):
    from engine.services.generation import generate
    from engine.services.runtime_config import EngineRuntimeConfig

    return generate(
        project=project,
        output_type="dbt",
        output_path=root,
        runtime_config=EngineRuntimeConfig(
            project_name="shop", keep_unchanged_files=keep
        ),
    )


def _by_hand(path: Path) -> str:
    """The generated file's call, rewritten by hand."""
    generated = path.read_text(encoding="utf-8")
    assert "{{ datavault4dbt.hub(yaml_metadata=yaml_metadata) }}" in generated
    rewritten = generated.replace(
        "{%- set yaml_metadata -%}", "-- written by hand\n{%- set metadata -%}"
    ).replace("yaml_metadata=yaml_metadata", "yaml_metadata=metadata")
    path.write_text(rewritten, encoding="utf-8", newline="\n")
    return rewritten


@pytest.mark.parametrize("keep", [True, False])
def test_generation_keeps_the_file_only_with_the_setting(tmp_path, project, keep):
    import_shop(project, shop(tmp_path))
    root = tmp_path / "dbt"
    _generate(project, root, keep)
    hub = next(root.rglob("customer_h.sql"))
    rewritten = _by_hand(hub)

    report = _generate(project, root, keep)

    kept = [i for i in report.issues if i.code == "write.files_kept_unchanged"]
    if not keep:
        assert hub.read_text(encoding="utf-8") != rewritten
        assert not kept
        return
    assert hub.read_text(encoding="utf-8") == rewritten
    (info,) = kept
    relative = hub.relative_to(root).as_posix()
    assert info.message.endswith(f"(setting keep_unchanged_files): {relative}")
    # Recorded as TurboVault's file as it is now
    from engine.services.generation.dbt_target import RECORD, checksum

    record = json.loads((root / RECORD).read_text(encoding="utf-8"))
    assert record["files"][relative] == checksum(rewritten)


def test_a_hubs_sources_in_another_notation_build_the_same():
    """A source's name alone takes the Hub's hash key and business keys."""
    listed = """{%- set yaml_metadata -%}
source_models:
    - name: stg__crm__customer
      bk_columns:
          - ID
hashkey: hk_customer_h
business_keys:
    - ID
{%- endset -%}
{{ datavault4dbt.hub(yaml_metadata=yaml_metadata) }}
"""
    named = """{{ datavault4dbt.hub(hashkey='hk_customer_h', business_keys='ID',
    source_models='stg__crm__customer') }}"""

    assert _same(named, listed)
    assert not _same(named.replace("business_keys='ID'", "business_keys='NO'"), listed)


def test_config_given_a_dict_is_the_same_config():
    assert _same(
        BY_HAND.replace(
            '{{ config(tags=["satellite", "raw_vault"], materialized="view", '
            'schema="rdv") }}',
            "{{ config({'materialized': 'view', 'schema': 'rdv', "
            "'tags': ['satellite', 'raw_vault']}) }}",
        )
    )


def test_an_empty_custom_record_source_is_none():
    """datavault4dbt writes a PIT's custom_rsrc only where it is something."""
    pit = (
        "{{ datavault4dbt.pit(tracked_entity='customer_h', hashkey='hk_customer_h', "
        "sat_names=['customer_s_v1'], snapshot_relation='control_snap_v1', "
        "dimension_key='hk_customer_d'%s) }}"
    )

    assert _same(pit % ", custom_rsrc=''", pit % "")
    assert not _same(pit % ", custom_rsrc='crm'", pit % "")
