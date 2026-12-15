"""What of a dbt project's own files an import keeps (spec D46 onward).

Model YAML the project keeps in its own files, config() values that call a
macro, and the sources as the project declares them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.imports.dbt.test_dbt_mapping import (
    CUSTOMER_H,
    CUSTOMER_S_V0,
    codes,
    import_shop,
    shop,
)

pytestmark = pytest.mark.django_db


def _parse(path: Path, **options: Any):
    from engine.services.imports.dbt.parser import parse_dbt
    from engine.services.imports.types import DbtSource

    return parse_dbt(DbtSource(path=path, **options))


def _generate(project, tmp_path: Path):
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions

    return generate(
        project=project,
        output_type="dbt",
        output_path=tmp_path / "out",
        options=GenerationOptions(),
    )


def _described(node: tuple[str, dict[str, Any]], yaml_file: str):
    """The model, described in the dbt project's YAML file *yaml_file*."""
    unique_id, values = node
    return unique_id, {**values, "patch_path": f"shop://{yaml_file}"}


# ---------------------------------------------------------------------------
# Model YAML the dbt project keeps
# ---------------------------------------------------------------------------

SHARED_YAML = "models/raw_vault/raw_vault.yml"


def test_models_the_project_describes_keep_their_yaml(tmp_path):
    path = shop(
        tmp_path,
        _described(CUSTOMER_H, SHARED_YAML),
        _described(CUSTOMER_S_V0, SHARED_YAML),
    )

    domain, issues = _parse(path)

    assert domain.hubs["customer_h"].outputs["hub"].generate_yaml is False
    satellite = domain.satellites["customer_s"]
    assert satellite.outputs["satellite_v0"].generate_yaml is False
    # A model the project doesn't describe gets TurboVault's YAML
    assert "hub" not in (domain.hubs["order_h"].outputs or {}) or (
        domain.hubs["order_h"].outputs["hub"].generate_yaml is None
    )
    (kept,) = (i for i in issues if i.code == "dbt.model_yaml_kept")
    assert kept.severity == "info"
    assert "2 models" in kept.message and SHARED_YAML in kept.message


def test_turbovaults_yaml_for_every_model_on_request(tmp_path):
    path = shop(tmp_path, _described(CUSTOMER_H, SHARED_YAML))

    domain, issues = _parse(path, keep_model_yaml=False)

    outputs = domain.hubs["customer_h"].outputs or {}
    assert "hub" not in outputs or outputs["hub"].generate_yaml is None
    (replaced,) = (i for i in issues if i.code == "dbt.model_yaml_replaced")
    assert replaced.severity == "warning"
    assert SHARED_YAML in replaced.message
    assert "dbt.model_yaml_kept" not in codes(issues)


def test_yaml_turbovault_wrote_stays_turbovaults(tmp_path):
    """A model whose YAML file TurboVault's generation record lists: the file
    is TurboVault's, so it keeps generating it (a generated project
    imported back)."""
    import json

    own = "models/raw_vault/hubs/customer_h.yml"
    path = shop(tmp_path, _described(CUSTOMER_H, own))
    (tmp_path / "dbt_project.yml").write_text(
        "name: shop\nversion: '1.0'\nprofile: shop\n", encoding="utf-8"
    )
    (tmp_path / ".turbovault").mkdir()
    (tmp_path / ".turbovault" / "generated.json").write_text(
        json.dumps({"files": {own: "0" * 64}}), encoding="utf-8"
    )

    domain, issues = _parse(path)

    outputs = domain.hubs["customer_h"].outputs or {}
    assert "hub" not in outputs or outputs["hub"].generate_yaml is None
    assert "dbt.model_yaml_kept" not in codes(issues)


def test_a_kept_models_yaml_isnt_generated(tmp_path, project):
    path = shop(tmp_path, _described(CUSTOMER_H, SHARED_YAML))
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    yaml_files = {p.stem for p in (tmp_path / "out").rglob("*.yml")}
    assert "customer_h" not in yaml_files
    assert "order_h" in yaml_files


def _tagged(node: tuple[str, dict[str, Any]], tags: list[str], call: str = ""):
    """The model with *tags* in effect (dbt records those of its folder,
    YAML file and config() call alike); *call* its own config() call."""
    unique_id, values = node
    code = values["raw_code"]
    if call:
        code = f"{{{{ config({call}) }}}}\n{code}"
    return unique_id, {
        **values,
        "raw_code": code,
        "config": {"tags": tags},
        "unrendered_config": {"tags": tags},
    }


def test_a_kept_yaml_files_tags_arent_stored(tmp_path):
    """dbt adds up the tags of the YAML file and the config() call: the
    kept YAML file gives its own."""
    hub = _described(_tagged(CUSTOMER_H, ["Customers", "pii"]), SHARED_YAML)
    satellite = _described(
        _tagged(CUSTOMER_S_V0, ["Customers", "pii"], call="tags=['pii']"),
        SHARED_YAML,
    )

    domain, _ = _parse(shop(tmp_path, hub, satellite))

    assert domain.hubs["customer_h"].outputs["hub"].tags is None
    assert domain.satellites["customer_s"].outputs["satellite_v0"].tags == ["pii"]

    # Its YAML replaced by TurboVault's, the model keeps them all
    domain, _ = _parse(shop(tmp_path, hub, satellite), keep_model_yaml=False)

    assert domain.hubs["customer_h"].outputs["hub"].tags == ["Customers", "pii"]


# ---------------------------------------------------------------------------
# config() values that call a macro
# ---------------------------------------------------------------------------

HOOK = """my_hook(
        flag=false,
        where="where record_source in ('crm')"
    )"""


def _with_hook(node: tuple[str, dict[str, Any]]):
    """The model with a post_hook that calls a macro, as dbt records it."""
    unique_id, values = node
    code = values["raw_code"].replace(
        "{{ config(materialized='incremental') }}",
        "{{ config(\n    materialized='incremental',\n    post_hook=" + HOOK + "\n) }}",
    )
    assert code != values["raw_code"]
    return unique_id, {
        **values,
        "raw_code": code,
        "unrendered_config": {
            "materialized": "incremental",
            "post_hook": "my_hook(flag=False, where=\"where record_source in ('crm')\")",
        },
    }


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("{{ config(post_hook=my_hook(x=false)) }}", {"post_hook": "my_hook(x=false)"}),
        ("{{ config(enabled=var('on'), unique_key='id') }}", {"enabled": "var('on')"}),
        # Literals are dbt's to record
        ("{{ config(post_hook='select 1', tags=['a'], full_refresh=false) }}", {}),
        ("{{ config({'post_hook': '{{ my_hook() }}'}) }}", {}),
        # Other calls named config
        ("{{ model.config(x=y()) }} {{ config.get('z', w()) }}", {}),
    ],
)
def test_a_config_value_the_model_computes(code, expected):
    from engine.services.expressions import expression_text
    from engine.services.imports.dbt.config_call import config_expressions

    found = config_expressions(code)

    assert {key: expression_text(value) for key, value in found.items()} == expected


def test_a_list_of_hooks_keeps_its_literal_items():
    from engine.services.expressions import expression
    from engine.services.imports.dbt.config_call import config_expressions

    found = config_expressions("{{ config(pre_hook=['select 1', my_hook(1)]) }}")

    assert found == {"pre_hook": ["select 1", expression("my_hook(1)")]}


def test_a_hook_calling_a_macro_is_generated_as_the_model_has_it(tmp_path, project):
    from engine.models import ModelOutput
    from engine.services.expressions import expression

    path = shop(tmp_path, _with_hook(CUSTOMER_H))
    assert import_shop(project, path).status == "success"

    output = ModelOutput.objects.get(hub__hub_physical_name="customer_h", kind="hub")
    assert output.config == {"post_hook": expression(HOOK)}

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    (sql,) = (tmp_path / "out").rglob("customer_h.sql")
    assert "    post_hook=" + HOOK + "\n" in sql.read_text(encoding="utf-8")

    again = import_shop(project, path)
    assert [
        (e.ref.type, e.ref.name)
        for e in again.plan.entities
        if e.action not in ("unchanged", "skip")
    ] == []


# ---------------------------------------------------------------------------
# The sources as the dbt project declares them (spec D48)
# ---------------------------------------------------------------------------

SOURCES_FILE = "models/sources/webshop.yml"
HOURLY = {
    "warn_after": {"count": 12, "period": "hour"},
    "error_after": {"count": None, "period": None},
    "filter": None,
}
LOADED_QUERY = "select max(loaded_at)\nfrom raw.webshop_loads"


def _dbt_source(
    source_name: str,
    table: str,
    columns: Any = (),
    *,
    file: str = SOURCES_FILE,
    **properties: Any,
) -> tuple[str, dict[str, Any]]:
    """A dbt source table as dbt's manifest records it."""
    from tests.imports.dbt.test_dbt_mapping import source

    unique_id, node = source(source_name, table, columns or [])
    node.update(
        {
            "original_file_path": file,
            "config": {"enabled": True},
            "unrendered_config": {},
            **properties,
        }
    )
    return unique_id, node


def _source_test(
    name: str,
    source_name: str,
    table: str,
    *,
    column: str | None = None,
    namespace: str | None = None,
    arguments: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """A generic test the dbt project declares on a source table."""
    from tests.imports.dbt.test_dbt_mapping import PROJECT

    kwargs: dict[str, Any] = {
        "model": f"{{{{ get_where_subquery(source('{source_name}', '{table}')) }}}}",
        **(arguments or {}),
    }
    if column:
        kwargs["column_name"] = column
    unique_id = f"test.{PROJECT}.{name}_{table}_{column or 'table'}"
    return unique_id, {
        "resource_type": "test",
        "package_name": PROJECT,
        "name": f"{name}_{table}",
        "original_file_path": SOURCES_FILE,
        "test_metadata": {"name": name, "namespace": namespace, "kwargs": kwargs},
        "column_name": column,
        "attached_node": None,
        "config": {"severity": "ERROR"},
        "unrendered_config": config or {},
        "depends_on": {"nodes": [f"source.{PROJECT}.{source_name}.{table}"]},
    }


WEBSHOP_CUSTOMERS = _dbt_source(
    "Webshop",
    "customers",
    ["CUSTOMER_ID", "EMAIL"],
    identifier="WS_CUSTOMERS_V2",
    freshness=HOURLY,
    source_meta={"owner": "web team"},
    meta={"owner": "web team", "pii": True},
    unrendered_config={"loaded_at_query": LOADED_QUERY},
    loaded_at_query=LOADED_QUERY,
)
WEBSHOP_CARTS = _dbt_source(
    "Webshop",
    "carts",
    freshness=HOURLY,
    source_meta={"owner": "web team"},
    meta={"owner": "web team"},
)
# A second source in the same file
PAYMENTS = _dbt_source("payments", "transfers", ["TRANSFER_ID"], tags=["finance"])

WEBSHOP_TESTS = [
    _source_test(
        "expression_is_true",
        "Webshop",
        "customers",
        namespace="dbt_utils",
        arguments={"expression": "length(email) > 3", "where": "email is not null"},
        config={"severity": "warn"},
    ),
    _source_test("not_null", "Webshop", "customers", column="CUSTOMER_ID"),
    # A column the table doesn't list
    _source_test("unique", "Webshop", "carts", column="CART_ID"),
    # A singular test reading a source stays the project's file
    (
        "test.shop.carts_are_recent",
        {
            "resource_type": "test",
            "package_name": "shop",
            "name": "carts_are_recent",
            "raw_code": "select * from {{ source('Webshop', 'carts') }}",
            "depends_on": {"nodes": ["source.shop.Webshop.carts"]},
        },
    ),
]


def _webshop(tmp_path: Path, *, dbt_version: str = "1.10.0", flags=None) -> Path:
    import json

    path = shop(
        tmp_path, *WEBSHOP_TESTS, sources=(WEBSHOP_CUSTOMERS, WEBSHOP_CARTS, PAYMENTS)
    )
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["metadata"]["dbt_version"] = dbt_version
    path.write_text(json.dumps(manifest), encoding="utf-8")
    if flags is not None:
        (tmp_path / "dbt_project.yml").write_text(
            "name: shop\nprofile: shop\nflags:\n"
            + "".join(
                f"  {key}: {str(value).lower()}\n" for key, value in flags.items()
            ),
            encoding="utf-8",
        )
    return path


def _tables(domain, system: str) -> dict[str, Any]:
    return {t.physical_name: t for t in domain.source_systems[system].tables.values()}


def test_a_sources_name_file_and_properties_are_kept(tmp_path):
    domain, issues = _parse(_webshop(tmp_path))

    webshop = domain.source_systems["Webshop"]
    assert webshop.dbt_source_name == "Webshop"
    assert webshop.sources_file == SOURCES_FILE
    # What both tables share is the source's; configs since dbt 1.10
    assert webshop.dbt_properties == {
        "config": {
            "freshness": {"warn_after": {"count": 12, "period": "hour"}},
            "meta": {"owner": "web team"},
        }
    }
    tables = _tables(domain, "Webshop")
    customers = tables["customers"]
    assert customers.warehouse_identifier == "WS_CUSTOMERS_V2"
    assert customers.dbt_properties == {
        "config": {"loaded_at_query": LOADED_QUERY, "meta": {"pii": True}}
    }
    assert tables["carts"].warehouse_identifier == ""
    assert tables["carts"].dbt_properties == {}
    # A source named as TurboVault names it keeps no name of its own
    payments = domain.source_systems["payments"]
    assert payments.dbt_source_name == ""
    assert payments.sources_file == SOURCES_FILE
    assert payments.dbt_properties == {"config": {"tags": ["finance"]}}
    # The identifier is kept: no warning any more
    assert not [i for i in issues if "WS_CUSTOMERS_V2" in i.message]


def test_a_sources_tests_are_kept(tmp_path):
    domain, _issues = _parse(_webshop(tmp_path))

    tables = _tables(domain, "Webshop")
    customers = tables["customers"]
    assert customers.data_tests == [
        {
            "dbt_utils.expression_is_true": {
                "expression": "length(email) > 3",
                "where": "email is not null",
                "config": {"severity": "warn"},
            }
        }
    ]
    assert customers.columns["customer_id"].data_tests == ["not_null"]
    assert customers.columns["email"].data_tests == []
    # On a column the table doesn't list: the table's test, naming it
    assert tables["carts"].data_tests == [{"unique": {"column_name": "CART_ID"}}]


@pytest.mark.parametrize(
    ("dbt_version", "flags", "nested"),
    [
        ("1.12.0", None, True),
        ("1.10.4", None, False),
        ("1.10.4", {"require_generic_test_arguments_property": True}, True),
        ("2026.12.1+abc", {"require_generic_test_arguments_property": False}, False),
    ],
)
def test_test_arguments_where_the_dbt_version_reads_them(
    tmp_path, dbt_version, flags, nested
):
    domain, _issues = _parse(_webshop(tmp_path, dbt_version=dbt_version, flags=flags))

    (test,) = _tables(domain, "Webshop")["customers"].data_tests
    body = test["dbt_utils.expression_is_true"]
    assert ("arguments" in body) is nested
    assert body.get("arguments", body)["expression"] == "length(email) > 3"
    # The generated relationships tests follow the same rule
    found = domain.project_settings.found["test_arguments"]
    assert found.value == ("nested" if nested else "top_level")
    from engine.services.project_config import setting_location

    assert setting_location("test_arguments") == ("output", "test_arguments")


def test_before_dbt_1_10_properties_are_top_level(tmp_path):
    domain, _issues = _parse(_webshop(tmp_path, dbt_version="1.9.3"))

    assert domain.source_systems["Webshop"].dbt_properties == {
        "freshness": {"warn_after": {"count": 12, "period": "hour"}},
        "meta": {"owner": "web team"},
    }


def _sources_yaml(tmp_path: Path, relative: str = SOURCES_FILE) -> dict[str, Any]:
    import yaml

    return yaml.safe_load((tmp_path / "out" / relative).read_text(encoding="utf-8"))


def test_the_sources_are_generated_as_the_project_declares_them(tmp_path, project):
    path = _webshop(tmp_path)
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    data = _sources_yaml(tmp_path)
    # Both sources of the file, in one file
    sources = {source["name"]: source for source in data["sources"]}
    assert set(sources) == {"Webshop", "payments"}
    webshop = sources["Webshop"]
    assert webshop["config"] == {
        "freshness": {"warn_after": {"count": 12, "period": "hour"}},
        "meta": {"owner": "web team"},
    }
    tables = {table["name"]: table for table in webshop["tables"]}
    customers = tables["customers"]
    assert customers["identifier"] == "WS_CUSTOMERS_V2"
    assert customers["config"]["loaded_at_query"] == LOADED_QUERY
    (test,) = customers["data_tests"]
    assert test["dbt_utils.expression_is_true"]["where"] == "email is not null"
    columns = {column["name"]: column for column in customers["columns"]}
    assert columns["CUSTOMER_ID"]["data_tests"] == ["not_null"]
    # No invented description; no empty columns list (E25)
    assert "description" not in customers
    assert "columns" not in tables["carts"]
    text = (tmp_path / "out" / SOURCES_FILE).read_text(encoding="utf-8")
    assert "      loaded_at_query: |-\n" in text
    # TurboVault's own file for the other sources only
    assert not list((tmp_path / "out").rglob("source__webshop.yml"))
    assert list((tmp_path / "out").rglob("source__crm.yml"))

    again = import_shop(project, path)
    assert [
        (e.ref.type, e.ref.name)
        for e in again.plan.entities
        if e.action not in ("unchanged", "skip")
    ] == []


def test_a_stage_reads_the_source_by_its_dbt_name(tmp_path, project):
    from tests.imports.dbt.test_dbt_mapping import dv, model

    stage = model(
        "stg__webshop__customers",
        dv(
            "stage",
            """
            source_model:
                Webshop: customers
            ldts: LOAD_TS
            rsrc: '!webshop'
            hashed_columns:
                hk_customer_h: [CUSTOMER_ID]
            """,
        ),
        folder="models/staging",
    )
    path = shop(tmp_path, stage, sources=(WEBSHOP_CUSTOMERS, WEBSHOP_CARTS, PAYMENTS))
    assert import_shop(project, path).status == "success"

    report = _generate(project, tmp_path)

    (sql,) = (tmp_path / "out").rglob("stg__webshop__customers.sql")
    assert "source_model:\n    Webshop: customers\n" in sql.read_text(encoding="utf-8")
    assert "render.template_outdated" not in codes(report.issues)


def test_source_columns_described_lists_only_described_columns(tmp_path, project):
    from engine.models import SourceColumn

    assert import_shop(project, _webshop(tmp_path)).status == "success"
    SourceColumn.objects.filter(
        source_column_physical_name="EMAIL",
        source_table__physical_table_name="customers",
    ).update(description="Where we write to")
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions
    from engine.services.runtime_config import EngineRuntimeConfig

    generate(
        project=project,
        output_type="dbt",
        output_path=tmp_path / "out",
        options=GenerationOptions(),
        runtime_config=EngineRuntimeConfig(source_columns="described"),
    )

    data = _sources_yaml(tmp_path)
    webshop = next(s for s in data["sources"] if s["name"] == "Webshop")
    customers = next(t for t in webshop["tables"] if t["name"] == "customers")
    # EMAIL is described, CUSTOMER_ID tested
    assert [c["name"] for c in customers["columns"]] == ["CUSTOMER_ID", "EMAIL"]
    payments = next(s for s in data["sources"] if s["name"] == "payments")
    assert "columns" not in payments["tables"][0]


def test_the_import_suggests_described_columns(tmp_path):
    from tests.imports.dbt.test_dbt_mapping import write_manifest

    path = write_manifest(
        tmp_path, [], [WEBSHOP_CARTS, _dbt_source("Webshop", "orders"), PAYMENTS]
    )

    domain, issues = _parse(path)

    suggestion = domain.project_settings.suggestions["source_columns"]
    assert suggestion.value == "described"
    # Applied into config.yml's output: section
    from engine.services.project_config import setting_location

    assert setting_location("source_columns") == ("output", "source_columns")
    (note,) = (
        i
        for i in issues
        if i.code == "dbt.setting_suggested" and "source_columns" in i.message
    )
    assert "1 of 3 source tables list their columns" in note.message


def test_a_sources_file_outside_the_project_is_refused(django_setup):
    from engine.services.export.models import (
        ProjectExport,
        SourceSystemDef,
        SourceTableDef,
    )
    from engine.services.generation.validators import validate_export

    export = ProjectExport(
        project_name="shop",
        sources=[
            SourceSystemDef(
                name="crm",
                schema_name="crm_raw",
                sources_file="../shared/crm.yml",
                tables=[SourceTableDef(table_name="customer")],
            ),
            # A source without tables is reported, not a crash
            SourceSystemDef(name="erp", schema_name="erp_raw"),
        ],
    )

    result = validate_export(export)

    assert [(e.code, e.entity_name) for e in result.errors] == [("SRC_003", "crm")]
    assert ("SRC_002", "erp") in [(w.code, w.entity_name) for w in result.warnings]


def test_what_a_replaced_file_declares_besides_sources_is_kept():
    import textwrap

    from engine.services.generation.dbt_target import kept_sources

    old = textwrap.dedent(
        """
        version: 2
        sources:
          - name: Webshop
            tables:
              - name: customers
        models:
          - name: customer_report
            description: The project's own model
        """
    )
    new = "version: 2\nsources:\n  - name: Webshop\n    tables:\n      - name: customers\n"

    kept = kept_sources(old, new)

    assert kept == {
        "version": 2,
        "models": [
            {"name": "customer_report", "description": "The project's own model"}
        ],
    }
    assert kept_sources(new, new) is None


def _bundled_stage() -> str:
    from engine.services.generation.template_resolver import TEMPLATES_DIR

    return (TEMPLATES_DIR / "dbt" / "sql" / "stage.sql.j2").read_text(encoding="utf-8")


def _stage_before_d48(current: str) -> str:
    """The bundled stage model of 0.28, before it named dbt sources as the
    project declares them."""
    old = (
        current.replace(
            "[# The dbt source as the project's sources declare it #]\n", ""
        )
        .replace(
            "[[ dbt_source_name or (source_system | technical_name) ]]:",
            "[[ source_system | technical_name ]]:",
        )
        .replace(
            "[[ prejoin.target_dbt_source_name or ((prejoin.target_source_system "
            "or source_system) | technical_name) ]]",
            "[[ (prejoin.target_source_system or source_system) | technical_name ]]",
        )
    )
    assert old != current
    return old


def test_migration_0037_refreshes_the_unedited_stage_model(project, tmp_path):
    """Unedited copies of the previous stage model get the current one; an
    edited copy that lowercases the dbt source's name warns."""
    import importlib

    from django.apps import apps
    from engine.models import SourceSystem
    from engine.models.templates import ModelTemplate

    module = importlib.import_module(
        "engine.migrations.0037_refresh_templates_dbt_sources"
    )
    current = _bundled_stage()
    old = _stage_before_d48(current)
    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash
    # The hash the migration knows is the previous bundled model's
    assert module.BUNDLED_HASHES[("dbt", "stage", "sql")] == frozenset(
        {content_hash(old)}
    )

    assert import_shop(project, shop(tmp_path)).status == "success"
    SourceSystem.objects.filter(project=project, name="crm").update(
        dbt_source_name="CRM"
    )
    row = ModelTemplate.objects.create(
        name="stage (previous)",
        framework="dbt",
        entity_type="stage",
        sql_template_content=old,
    )

    report = _generate(project, tmp_path / "before")

    outdated = [i for i in report.issues if i.code == "render.template_outdated"]
    assert outdated and "'CRM'" in outdated[0].message

    module.refresh_bundled_templates(apps, None)
    row.refresh_from_db()
    assert row.sql_template_content == current

    report = _generate(project, tmp_path)

    assert "render.template_outdated" not in codes(report.issues)
    (sql,) = (tmp_path / "out").rglob("stg__crm__customer.sql")
    assert "source_model:\n    CRM: customer\n" in sql.read_text(encoding="utf-8")
