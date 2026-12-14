"""What a dbt project's stages compute, imported (spec D37 onward).

The inputs of a hash value come from the entities: a Hub's keys, a Link's Hub
references and dependent child keys, a Satellite's columns. Where a stage
hashes them in another order, the order is imported (Hub references, hash
diff positions); where it hashes other columns, that is reported, not
copied. Hash columns no entity computes are kept on the table for the dbt
models reading them. A stage's multi-active setting lives on its table. A
satellite on a table its Hub doesn't load from makes the Hub load from it.
"""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

import pytest
import yaml

from tests.imports.dbt.test_dbt_mapping import (
    CUSTOMER,
    CUSTOMER_H,
    CUSTOMER_S_V0,
    CUSTOMER_S_V1,
    ORDER_CUSTOMER_L,
    ORDER_H,
    ORDERS,
    STG_CUSTOMER,
    codes,
    dv,
    import_shop,
    map_manifest,
    model,
    source,
    write_manifest,
)

pytestmark = pytest.mark.django_db


def _stage_orders(hashed_columns: str, extra: str = "") -> tuple[str, dict]:
    """stg__crm__orders with the given hashed_columns block (indented 4)."""
    return model(
        "stg__crm__orders",
        dv(
            "stage",
            "source_model:\n    crm: orders\nldts: LOAD_TS\nrsrc: '!crm'\n"
            "hashed_columns:\n" + hashed_columns + extra,
        ),
        folder="models/staging",
    )


STANDARD_ORDER_HASHES = (
    "    hk_order_h: [ORDER_ID]\n"
    "    hk_customer_h: [CUSTOMER_ID]\n"
    "    hk_order_customer_l: [ORDER_ID, CUSTOMER_ID, LINE_NO]\n"
)


def _manifest(tmp_path: Path, *nodes, stage_orders=None, sources=()) -> Path:
    return write_manifest(
        tmp_path,
        [
            STG_CUSTOMER,
            stage_orders or _stage_orders(STANDARD_ORDER_HASHES),
            CUSTOMER_H,
            ORDER_H,
            ORDER_CUSTOMER_L,
            CUSTOMER_S_V0,
            CUSTOMER_S_V1,
            *nodes,
        ],
        [CUSTOMER, ORDERS, *sources],
    )


def _with_stage_hashdiff(columns: str) -> tuple[str, dict]:
    """stg__crm__customer hashing ``columns`` into hd_customer_s."""
    unique_id, node = STG_CUSTOMER
    code = re.sub(
        r"hd_customer_s:\n(\s+)is_hashdiff: true\n\s+columns:\n(?:\s+- \w+\n)+",
        lambda m: (
            f"hd_customer_s:\n{m.group(1)}is_hashdiff: true\n"
            f"{m.group(1)}columns: [{columns}]\n"
        ),
        node["raw_code"],
    )
    assert code != node["raw_code"]
    return unique_id, {**node, "raw_code": code}


def _generate(project, tmp_path: Path):
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions

    return generate(
        project=project,
        output_type="dbt",
        output_path=tmp_path / "out",
        options=GenerationOptions(),
    )


def _yaml_metadata(path: Path) -> dict:
    sql = path.read_text(encoding="utf-8")
    block = re.search(
        r"\{%- set yaml_metadata -%\}\n(.*?)\{%- endset -%\}", sql, re.DOTALL
    )
    assert block, sql
    return yaml.safe_load(block.group(1))


def _model_file(tmp_path: Path, name: str) -> Path:
    (found,) = (tmp_path / "out").rglob(f"{name}.sql")
    return found


# ---------------------------------------------------------------------------
# Hash diffs
# ---------------------------------------------------------------------------


def test_a_hash_diff_in_another_order_keeps_its_order(tmp_path):
    from engine.services.imports.domain import CLEAR

    path = _manifest(tmp_path)
    path = write_manifest(
        tmp_path,
        [
            _with_stage_hashdiff("EMAIL, NAME_UPPER"),
            _stage_orders(STANDARD_ORDER_HASHES),
            CUSTOMER_H,
            ORDER_H,
            ORDER_CUSTOMER_L,
            CUSTOMER_S_V0,
            CUSTOMER_S_V1,
        ],
        [CUSTOMER, ORDERS],
    )

    domain, issues = map_manifest(path)

    sat = domain.satellites["customer_s"]
    assert [
        (c.source_column_name, c.sort_order, c.hashdiff_sort_order) for c in sat.columns
    ] == [
        ("NAME_UPPER", 1, 2),
        ("EMAIL", 2, 1),
        ("LEGACY_CODE", 3, CLEAR),  # not in the hash diff
    ]
    assert "dbt.hash_inputs_differ" not in codes(issues)


def test_a_hash_diff_in_payload_order_stores_no_positions(tmp_path):
    from engine.services.imports.domain import CLEAR

    domain, _ = map_manifest(_manifest(tmp_path))

    sat = domain.satellites["customer_s"]
    assert {c.hashdiff_sort_order for c in sat.columns} == {CLEAR}


def test_a_hash_diff_hashing_other_columns_is_reported_not_copied(tmp_path):
    path = write_manifest(
        tmp_path,
        [
            _with_stage_hashdiff("NAME_UPPER, EMAIL, COUNTRY"),
            _stage_orders(STANDARD_ORDER_HASHES),
            CUSTOMER_H,
            ORDER_H,
            ORDER_CUSTOMER_L,
            CUSTOMER_S_V0,
            CUSTOMER_S_V1,
        ],
        [CUSTOMER, ORDERS],
    )

    domain, issues = map_manifest(path)

    (issue,) = (i for i in issues if i.code == "dbt.hash_inputs_differ")
    assert issue.severity == "warning"
    assert "'COUNTRY'" in issue.message
    sat = domain.satellites["customer_s"]
    assert "COUNTRY" not in [c.source_column_name for c in sat.columns]


def test_an_imported_hash_diff_order_is_generated(tmp_path, project):
    path = write_manifest(
        tmp_path,
        [
            _with_stage_hashdiff("EMAIL, NAME_UPPER"),
            _stage_orders(STANDARD_ORDER_HASHES),
            CUSTOMER_H,
            ORDER_H,
            ORDER_CUSTOMER_L,
            CUSTOMER_S_V0,
            CUSTOMER_S_V1,
        ],
        [CUSTOMER, ORDERS],
    )
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    stage = _yaml_metadata(_model_file(tmp_path, "stg__crm__customer"))
    assert stage["hashed_columns"]["hd_customer_s"]["columns"] == [
        "EMAIL",
        "NAME_UPPER",
    ]
    satellite = _yaml_metadata(_model_file(tmp_path, "customer_s_v0"))
    assert satellite["src_payload"] == ["NAME_UPPER", "EMAIL", "LEGACY_CODE"]


# ---------------------------------------------------------------------------
# Link hash keys
# ---------------------------------------------------------------------------


def test_a_link_takes_the_hub_order_its_stage_hashes(tmp_path):
    stage = _stage_orders(
        "    hk_order_h: [ORDER_ID]\n"
        "    hk_customer_h: [CUSTOMER_ID]\n"
        "    hk_order_customer_l: [CUSTOMER_ID, ORDER_ID, LINE_NO]\n"
    )

    domain, issues = map_manifest(_manifest(tmp_path, stage_orders=stage))

    link = domain.links["order_customer_l"]
    assert sorted((r.sort_order, r.hub_physical_name) for r in link.hub_references) == [
        (1, "customer_h"),
        (2, "order_h"),
    ]
    assert "dbt.link_hub_order" in codes(issues)
    assert "dbt.hash_inputs_differ" not in codes(issues)


def test_a_link_hash_order_the_hubs_cant_give_is_reported(tmp_path):
    # The dependent child key sits between the Hubs' keys
    stage = _stage_orders(
        "    hk_order_h: [ORDER_ID]\n"
        "    hk_customer_h: [CUSTOMER_ID]\n"
        "    hk_order_customer_l: [ORDER_ID, LINE_NO, CUSTOMER_ID]\n"
    )

    domain, issues = map_manifest(_manifest(tmp_path, stage_orders=stage))

    link = domain.links["order_customer_l"]
    assert [(r.sort_order, r.hub_physical_name) for r in link.hub_references] == [
        (1, "order_h"),
        (2, "customer_h"),
    ]
    (issue,) = (i for i in issues if i.code == "dbt.hash_inputs_differ")
    assert "ORDER_ID" in issue.message and issue.severity == "warning"


def test_the_link_order_reaches_the_generated_stage_and_link(tmp_path, project):
    stage = _stage_orders(
        "    hk_order_h: [ORDER_ID]\n"
        "    hk_customer_h: [CUSTOMER_ID]\n"
        "    hk_order_customer_l: [CUSTOMER_ID, ORDER_ID, LINE_NO]\n"
    )
    assert import_shop(project, _manifest(tmp_path, stage_orders=stage)).status == (
        "success"
    )

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    stage = _yaml_metadata(_model_file(tmp_path, "stg__crm__orders"))
    assert stage["hashed_columns"]["hk_order_customer_l"] == [
        "CUSTOMER_ID",
        "ORDER_ID",
        "LINE_NO",
    ]
    link = _yaml_metadata(_model_file(tmp_path, "order_customer_l"))
    assert link["foreign_hashkeys"][:2] == ["hk_customer_h", "hk_order_h"]


# ---------------------------------------------------------------------------
# Hash columns no entity computes
# ---------------------------------------------------------------------------


def _reader(name: str, sql: str, reads: str = "stg__crm__orders"):
    unique_id, node = model(name, sql, folder="models/business_vault")
    return unique_id, {**node, "depends_on": {"nodes": [f"model.shop.{reads}"]}}


def test_hash_columns_other_models_read_are_kept(tmp_path):
    stage = _stage_orders(
        STANDARD_ORDER_HASHES,
        "    hk_line_h: [ORDER_ID, LINE_NO]\n"
        "    hd_amount_s:\n"
        "        is_hashdiff: true\n"
        "        columns: [AMOUNT]\n"
        "    hk_unused_h: [AMOUNT]\n",
    )
    reader = _reader(
        "order_lines",
        "select HK_LINE_H, hd_amount_s from {{ ref('stg__crm__orders') }}",
    )

    domain, issues = map_manifest(_manifest(tmp_path, reader, stage_orders=stage))

    table = domain.source_systems["crm"].tables["crm|orders"]
    assert table.kept_hashed_columns == {
        "hk_line_h": ["ORDER_ID", "LINE_NO"],
        "hd_amount_s": {"is_hashdiff": True, "columns": ["AMOUNT"]},
    }
    (kept,) = (i for i in issues if i.code == "dbt.hash_columns_kept")
    assert "order_lines" in kept.message
    (dropped,) = (i for i in issues if i.code == "dbt.hash_columns_dropped")
    assert "'hk_unused_h'" in dropped.message
    # Hash columns the entities compute are theirs
    assert domain.source_systems["crm"].tables["crm|customer"].kept_hashed_columns == {}


def test_kept_hash_columns_are_generated_and_reimport_unchanged(tmp_path, project):
    stage = _stage_orders(
        STANDARD_ORDER_HASHES,
        "    hk_line_h: [ORDER_ID, LINE_NO]\n"
        "    hd_amount_s:\n"
        "        is_hashdiff: true\n"
        "        columns: [AMOUNT]\n",
    )
    reader = _reader(
        "order_lines",
        "select hk_line_h, hd_amount_s from {{ ref('stg__crm__orders') }}",
    )
    path = _manifest(tmp_path, reader, stage_orders=stage)
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    hashed = _yaml_metadata(_model_file(tmp_path, "stg__crm__orders"))["hashed_columns"]
    assert hashed["hk_line_h"] == ["ORDER_ID", "LINE_NO"]
    assert hashed["hd_amount_s"] == {"is_hashdiff": True, "columns": ["AMOUNT"]}

    again = import_shop(project, path)
    assert [
        (e.ref.type, e.ref.name)
        for e in again.plan.entities
        if e.action not in ("unchanged", "skip")
    ] == []


def _bundled_stage(template_type: str = "sql") -> str:
    from engine.services.generation.template_resolver import bundled_templates

    return next(
        t.path.read_text(encoding="utf-8")
        for t in bundled_templates("dbt")
        if (t.entity_type, t.template_type) == ("stage", template_type)
    )


def _content_hash(content: str) -> str:
    import importlib

    return importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash(content)


def test_a_stage_template_without_kept_columns_is_outdated_and_refreshed(
    tmp_path, project, monkeypatch
):
    """Migration 0035: unedited copies of the previous stage model get the
    current one; an edited copy that leaves the kept columns out warns."""
    import importlib

    from django.apps import apps
    from engine.models.templates import ModelTemplate

    stage = _stage_orders(STANDARD_ORDER_HASHES, "    hk_line_h: [ORDER_ID, LINE_NO]\n")
    reader = _reader(
        "order_lines", "select hk_line_h from {{ ref('stg__crm__orders') }}"
    )
    assert (
        import_shop(project, _manifest(tmp_path, reader, stage_orders=stage)).status
        == "success"
    )
    current = _bundled_stage()
    start = current.index("[# Hash columns kept")
    old = current[:start] + current[current.index("[% endif %]\n[% if prejoins %]") :]
    row = ModelTemplate.objects.create(
        name="stage (previous)",
        framework="dbt",
        entity_type="stage",
        sql_template_content=old,
        yaml_template_content=_bundled_stage("yaml"),
    )

    report = _generate(project, tmp_path / "before")

    (warning,) = (i for i in report.issues if i.code == "render.template_outdated")
    assert warning.entity.name == "stg__crm__orders"
    assert "'hk_line_h'" in warning.message

    module = importlib.import_module(
        "engine.migrations.0035_refresh_templates_stage_hashes"
    )
    monkeypatch.setitem(
        module.BUNDLED_HASHES, ("dbt", "stage", "sql"), frozenset({_content_hash(old)})
    )
    module.refresh_bundled_templates(apps, None)
    row.refresh_from_db()
    assert row.sql_template_content == current

    report = _generate(project, tmp_path)

    assert not [i for i in report.issues if i.code == "render.template_outdated"]
    hashed = _yaml_metadata(_model_file(tmp_path, "stg__crm__orders"))["hashed_columns"]
    assert hashed["hk_line_h"] == ["ORDER_ID", "LINE_NO"]


def test_the_superseded_stage_models_are_no_longer_current():
    import importlib

    module = importlib.import_module(
        "engine.migrations.0035_refresh_templates_stage_hashes"
    )
    assert (
        _content_hash(_bundled_stage())
        not in module.BUNDLED_HASHES[("dbt", "stage", "sql")]
    )


# ---------------------------------------------------------------------------
# A satellite's parent hash key
# ---------------------------------------------------------------------------

MAIL = source("crm", "customer_mail", ["CUST_ID", "MAIL", "LOAD_TS"])
STG_MAIL = model(
    "stg__crm__customer_mail",
    dv(
        "stage",
        """
        source_model:
            crm: customer_mail
        ldts: LOAD_TS
        rsrc: '!crm'
        hashed_columns:
            hk_customer_h: [CUST_ID]
            hd_customer_mail_s:
                is_hashdiff: true
                columns: [MAIL]
        """,
    ),
    folder="models/staging",
)
MAIL_S = model(
    "customer_mail_s_v0",
    dv(
        "sat_v0",
        """
        source_model: stg__crm__customer_mail
        parent_hashkey: hk_customer_h
        src_hashdiff: hd_customer_mail_s
        src_payload: [MAIL]
        """,
    ),
)


def test_a_hub_loads_from_the_stage_of_its_satellite(tmp_path):
    path = _manifest(tmp_path, STG_MAIL, MAIL_S, sources=[MAIL])

    domain, issues = map_manifest(path)

    (key,) = domain.hubs["customer_h"].columns[:1]
    assert ("crm|customer_mail", "CUST_ID") in [
        (m.source_table_identifier, m.source_column_name) for m in key.source_mappings
    ]
    (added,) = (i for i in issues if i.code == "dbt.hub_source_added")
    assert "customer_mail_s_v0" in added.message
    # The stage's hash key is now the Hub's: nothing to keep
    assert (
        domain.source_systems["crm"].tables["crm|customer_mail"].kept_hashed_columns
        == {}
    )


def test_the_satellites_stage_computes_its_parent_hash_key(tmp_path, project):
    path = _manifest(tmp_path, STG_MAIL, MAIL_S, sources=[MAIL])
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    hashed = _yaml_metadata(_model_file(tmp_path, "stg__crm__customer_mail"))[
        "hashed_columns"
    ]
    assert hashed["hk_customer_h"] == ["CUST_ID"]


# ---------------------------------------------------------------------------
# Multi-active
# ---------------------------------------------------------------------------

PHONES = source("crm", "phones", ["CUST_ID", "PHONE_TYPE", "VALID_FROM", "NUMBER"])


def _phones_stage(config: str) -> tuple[str, dict]:
    stage = textwrap.dedent(
        """
        source_model:
            crm: phones
        ldts: LOAD_TS
        rsrc: '!crm'
        hashed_columns:
            hk_customer_h: [CUST_ID]
            hd_customer_phone_ms:
                is_hashdiff: true
                columns: [PHONE_TYPE, VALID_FROM, NUMBER]
        """
    )
    return model(
        "stg__crm__phones", dv("stage", stage + config), folder="models/staging"
    )


PHONE_MS = model(
    "customer_phone_ms_v0",
    dv(
        "ma_sat_v0",
        """
        source_model: stg__crm__phones
        parent_hashkey: hk_customer_h
        src_hashdiff: hd_customer_phone_ms
        src_ma_key: [PHONE_TYPE, VALID_FROM]
        src_payload: [NUMBER]
        """,
    ),
)
MA_CONFIG = """
multi_active_config:
    multi_active_key: [PHONE_TYPE, VALID_FROM]
    main_hashkey_column: hk_customer_h
"""


def test_a_stage_keeps_its_multi_active_setting_on_its_table(tmp_path):
    path = _manifest(tmp_path, _phones_stage(MA_CONFIG), PHONE_MS, sources=[PHONES])

    domain, _ = map_manifest(path)

    table = domain.source_systems["crm"].tables["crm|phones"]
    assert table.multi_active_key == ["PHONE_TYPE", "VALID_FROM"]
    assert table.multi_active_main_hashkey == "hk_customer_h"
    assert domain.source_systems["crm"].tables["crm|orders"].multi_active_key == []


def test_a_multi_active_setting_without_its_parts_is_reported(tmp_path):
    config = "\nmulti_active_config:\n    multi_active_key: [PHONE_TYPE]\n"
    path = _manifest(tmp_path, _phones_stage(config), sources=[PHONES])

    domain, issues = map_manifest(path)

    assert domain.source_systems["crm"].tables["crm|phones"].multi_active_key == []
    assert any(
        i.code == "dbt.value_invalid" and "multi_active_config" in i.message
        for i in issues
    )


def test_the_whole_multi_active_key_is_generated(tmp_path, project):
    path = _manifest(tmp_path, _phones_stage(MA_CONFIG), PHONE_MS, sources=[PHONES])
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    stage = _yaml_metadata(_model_file(tmp_path, "stg__crm__phones"))
    assert stage["multi_active_config"] == {
        "multi_active_key": ["PHONE_TYPE", "VALID_FROM"],
        "main_hashkey_column": "hk_customer_h",
    }


def test_a_multi_active_setting_no_satellite_uses_is_kept(tmp_path, project):
    """The table's setting stays, for the dbt models outside TurboVault."""
    reader = _reader(
        "phones_bv", "select hk_customer_h from x", reads="stg__crm__phones"
    )
    path = _manifest(tmp_path, _phones_stage(MA_CONFIG), reader, sources=[PHONES])
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    stage = _yaml_metadata(_model_file(tmp_path, "stg__crm__phones"))
    assert stage["hashed_columns"]["hk_customer_h"] == ["CUST_ID"]
    assert stage["multi_active_config"]["multi_active_key"] == [
        "PHONE_TYPE",
        "VALID_FROM",
    ]


# ---------------------------------------------------------------------------
# Reference tables
# ---------------------------------------------------------------------------

COUNTRY = source("crm", "country", ["CODE", "NAME", "REGION", "LOAD_TS"])
REFERENCE = [
    model(
        "stg__crm__country",
        dv(
            "stage",
            """
            source_model:
                crm: country
            ldts: LOAD_TS
            rsrc: '!crm'
            hashed_columns:
                hd_country_rs:
                    is_hashdiff: true
                    columns: [NAME, REGION]
            """,
        ),
        folder="models/staging",
    ),
    model(
        "country_rh",
        dv("ref_hub", "ref_keys: [CODE]\nsource_models: stg__crm__country"),
    ),
    model(
        "country_rs_v0",
        dv(
            "ref_sat_v0",
            """
            source_model: stg__crm__country
            parent_ref_keys: [CODE]
            src_hashdiff: hd_country_rs
            src_payload: [NAME, REGION]
            """,
        ),
    ),
    model(
        "country_rs_v1",
        dv(
            "ref_sat_v1",
            "ref_sat_v0: country_rs_v0\nref_keys: [CODE]\nhashdiff: hd_country_rs",
        ),
    ),
]


def _reference_table(columns: str) -> tuple[str, dict]:
    return model(
        "country_r",
        dv(
            "ref_table",
            "ref_hub: country_rh\nref_satellites:\n    country_rs_v1:\n"
            f"        exclude: [{columns}]\n",
        ),
    )


def test_a_reference_table_may_exclude_the_satellites_own_columns(tmp_path, project):
    path = _manifest(
        tmp_path,
        *REFERENCE,
        _reference_table("hd_country_rs, REGION"),
        sources=[COUNTRY],
    )
    result = import_shop(project, path)
    assert result.status == "success"
    assert not [
        i
        for i in result.issues
        if i.code == "dbt.column_unknown" and "Reference table" in i.message
    ]

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    table = _yaml_metadata(_model_file(tmp_path, "country_r"))
    assert sorted(table["ref_satellites"]["country_rs_v1"]["exclude"]) == [
        "REGION",
        "hd_country_rs",
    ]


def test_a_reference_table_column_the_view_lacks_is_kept_with_a_warning(tmp_path):
    path = _manifest(
        tmp_path, *REFERENCE, _reference_table("NO_SUCH"), sources=[COUNTRY]
    )

    domain, issues = map_manifest(path)

    (issue,) = (
        i
        for i in issues
        if i.code == "dbt.column_unknown" and "Reference table" in i.message
    )
    assert "'NO_SUCH'" in issue.message
    (assignment,) = domain.reference_tables["country_r"].satellite_assignments
    assert assignment.exclude_columns == ["NO_SUCH"]


def test_a_link_satellites_multi_active_setting_names_the_link_hash_key(
    tmp_path, project
):
    """Without a setting of the table's own, the stage takes its satellite's."""
    order_ms = model(
        "order_line_ms_v0",
        dv(
            "ma_sat_v0",
            """
            source_model: stg__crm__orders
            parent_hashkey: hk_order_customer_l
            src_hashdiff: hd_order_line_ms
            src_ma_key: [LINE_NO]
            src_payload: [AMOUNT]
            """,
        ),
    )
    stage = _stage_orders(
        STANDARD_ORDER_HASHES,
        "    hd_order_line_ms:\n"
        "        is_hashdiff: true\n"
        "        columns: [LINE_NO, AMOUNT]\n",
    )
    path = _manifest(tmp_path, order_ms, stage_orders=stage)
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    stage = _yaml_metadata(_model_file(tmp_path, "stg__crm__orders"))
    assert stage["multi_active_config"] == {
        "multi_active_key": "LINE_NO",
        "main_hashkey_column": "hk_order_customer_l",
    }


def test_a_hash_key_the_stage_doesnt_compute_is_an_error(tmp_path, project):
    from engine.models import HubSourceMapping, SourceTable

    path = _manifest(tmp_path, STG_MAIL, MAIL_S, sources=[MAIL])
    assert import_shop(project, path).status == "success"
    # The Hub no longer loads from the satellite's table; a multi-active
    # setting names a hash key no entity computes
    HubSourceMapping.objects.filter(
        staging_column__source_column__source_table__physical_table_name=(
            "customer_mail"
        )
    ).delete()
    SourceTable.objects.filter(physical_table_name="orders").update(
        multi_active_key=["LINE_NO"], multi_active_main_hashkey="hk_line_h"
    )

    report = _generate(project, tmp_path)

    errors = [i for i in report.issues if i.code == "validate.stage.missing_hashkey"]
    assert {(i.entity.type, i.entity.name) for i in errors} == {
        ("satellite", "customer_mail_s"),
        ("stage", "stg__crm__orders"),
    }, [i.message for i in errors]


def test_a_multi_active_setting_nothing_computes_the_key_of_is_dropped(tmp_path):
    path = _manifest(tmp_path, _phones_stage(MA_CONFIG), sources=[PHONES])

    domain, issues = map_manifest(path)

    table = domain.source_systems["crm"].tables["crm|phones"]
    assert (table.multi_active_key, table.multi_active_main_hashkey) == ([], "")
    (dropped,) = (
        i
        for i in issues
        if i.code == "dbt.hash_columns_dropped" and "phones" in i.message
    )
    assert "'multi_active_config'" in dropped.message


def test_a_model_selecting_all_columns_of_the_stage_reads_its_hashes(tmp_path):
    stage = _stage_orders(STANDARD_ORDER_HASHES, "    hk_line_h: [ORDER_ID, LINE_NO]\n")
    reader = _reader(
        "orders_distinct", "select distinct *\nfrom {{ ref('stg__crm__orders') }}"
    )

    domain, _ = map_manifest(_manifest(tmp_path, reader, stage_orders=stage))

    table = domain.source_systems["crm"].tables["crm|orders"]
    assert table.kept_hashed_columns == {"hk_line_h": ["ORDER_ID", "LINE_NO"]}


def test_a_hash_diff_hashing_none_of_the_payload_leaves_all_columns_in(tmp_path):
    """Nothing tells which columns detect changes: all do, as by default."""
    path = write_manifest(
        tmp_path,
        [
            _with_stage_hashdiff("COUNTRY"),
            _stage_orders(STANDARD_ORDER_HASHES),
            CUSTOMER_H,
            ORDER_H,
            ORDER_CUSTOMER_L,
            CUSTOMER_S_V0,
            CUSTOMER_S_V1,
        ],
        [CUSTOMER, ORDERS],
    )

    domain, issues = map_manifest(path)

    sat = domain.satellites["customer_s"]
    assert all(c.include_in_delta_detection for c in sat.columns)
    (issue,) = (i for i in issues if i.code == "dbt.hash_inputs_differ")
    assert "'COUNTRY'" in issue.message and "doesn't hash" in issue.message


def test_a_satellite_without_delta_columns_is_an_error(tmp_path, project):
    from engine.models import SatelliteColumn

    assert import_shop(project, _manifest(tmp_path)).status == "success"
    SatelliteColumn.objects.filter(
        satellite__satellite_physical_name="customer_s"
    ).update(include_in_delta_detection=False)

    report = _generate(project, tmp_path)

    assert [
        (i.entity.type, i.entity.name)
        for i in report.issues
        if i.code == "validate.satellite.no_hashdiff_columns"
    ] == [("satellite", "customer_s")]
