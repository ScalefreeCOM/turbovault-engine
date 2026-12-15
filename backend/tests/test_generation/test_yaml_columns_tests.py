"""What the generated models' YAML names, describes and tests (spec D54-D56).

- D54: the columns datavault4dbt adds are named as the project's variables
  name them (``datavault4dbt.ldts_alias``, ...), else datavault4dbt's
  defaults; a satellite v1, a PIT and a record-tracking satellite list the
  columns datavault4dbt writes.
- D55: ``output.default_descriptions`` off leaves out the generic
  descriptions; stored descriptions stay.
- D56: ``output.tests`` turns each generated test off on its own.
- Migration 0041 refreshes unedited workspace copies of the YAML templates.
"""

from __future__ import annotations

import importlib

import pytest
import yaml

from tests.test_generation.test_generated_tests import _generate, _tested_columns
from tests.test_generation.test_model_outputs import build_project

pytestmark = pytest.mark.django_db

ALIASES = {
    "datavault4dbt.ldts_alias": "load_date",
    "datavault4dbt.rsrc_alias": "record_source",
    "datavault4dbt.ledts_alias": "load_end_date",
    "datavault4dbt.sdts_alias": "snapshot_date",
    "datavault4dbt.is_current_col_alias": "is_current_row",
}


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _models(files: dict[str, dict]) -> dict[str, dict]:
    """Every generated model's YAML entry, by model name."""
    return {
        model["name"]: model
        for content in files.values()
        if isinstance((content or {}).get("models"), list)
        for model in content["models"]
    }


def _columns(model: dict) -> dict[str, dict]:
    return {column["name"]: column for column in model.get("columns", [])}


def _satellite_model(project, version: str = "v1") -> str:
    """CUSTOMER_S's v0 table's or v1 view's model name."""
    from engine.models import Satellite
    from engine.services.export.model_outputs import ModelOutputs
    from engine.services.runtime_config import resolve_runtime_config

    outputs = ModelOutputs(project, resolve_runtime_config(project, None))
    satellite = Satellite.objects.get(satellite_physical_name="CUSTOMER_S")
    return getattr(outputs, f"satellite_{version}")(satellite).model_name


def _v1_name(project) -> str:
    return _satellite_model(project, "v1")


# -- D54: column names ----------------------------------------------------------


def test_columns_are_named_as_the_projects_variables_name_them(project, tmp_path):
    models = _models(_generate(project, tmp_path, global_vars=ALIASES))

    hub = _columns(models["CUSTOMER_H"])
    assert {"load_date", "record_source"} <= set(hub)
    assert not {"ldts", "rsrc"} & set(hub)
    v1 = _columns(models[_v1_name(project)])
    assert {"load_date", "record_source", "load_end_date", "is_current_row"} <= set(v1)
    pit = _columns(models["CUSTOMER_PIT"])
    assert "snapshot_date" in pit
    assert any(name.startswith("load_date_") for name in pit)


def test_without_variables_columns_have_datavault4dbts_names(project, tmp_path):
    models = _models(_generate(project, tmp_path))

    assert {"ldts", "rsrc"} <= set(_columns(models["CUSTOMER_H"]))
    v1 = _columns(models[_v1_name(project)])
    assert {"ldts", "rsrc", "ledts", "IS_CURRENT"} <= set(v1)
    assert "load_end_date" not in v1


def test_a_v1_view_without_the_flag_lists_no_is_current_column(project, tmp_path):
    from engine.models import Satellite

    Satellite.objects.filter(satellite_physical_name="CUSTOMER_S").update(
        v1_add_is_current_flag=False
    )

    v1 = _columns(_models(_generate(project, tmp_path))[_v1_name(project)])

    assert "IS_CURRENT" not in v1
    assert "ledts" in v1


def test_a_pit_lists_the_columns_datavault4dbt_writes_per_satellite(project, tmp_path):
    pit = _columns(_models(_generate(project, tmp_path))["CUSTOMER_PIT"])

    satellite_columns = [name for name in pit if name.startswith(("hk_C", "ldts_"))]
    assert satellite_columns
    for name in satellite_columns:
        model = name.split("_", 1)[1]
        assert f"hk_{model}" in pit and f"ldts_{model}" in pit
    assert not [name for name in pit if name.endswith(("_ldts", "_ledts"))]


@pytest.mark.parametrize(
    "global_vars, expected",
    [
        ({"datavault4dbt.ldts_alias": "load_date"}, "load_date"),
        # Under the package's scope
        ({"datavault4dbt": {"datavault4dbt.ldts_alias": "scoped"}}, "scoped"),
        # Not plain text: datavault4dbt's default
        ({"datavault4dbt.ldts_alias": "{{ env_var('LDTS') }}"}, "ldts"),
        ({"datavault4dbt.ldts_alias": ""}, "ldts"),
        ({}, "ldts"),
    ],
)
def test_a_variable_names_the_column_when_it_is_plain_text(global_vars, expected):
    from engine.services.generation.yaml_columns import DatavaultColumns

    assert DatavaultColumns.from_vars(global_vars).ldts == expected


# -- D55: default descriptions -------------------------------------------------


def _descriptions(model: dict) -> list[str]:
    found = [model["description"]] if "description" in model else []
    return found + [
        c["description"] for c in model.get("columns", []) if "description" in c
    ]


def test_without_default_descriptions_only_stored_ones_are_written(project, tmp_path):
    from engine.models import Hub

    Hub.objects.filter(hub_physical_name="CUSTOMER_H").update(
        description="Our customers"
    )

    models = _models(_generate(project, tmp_path, default_descriptions=False))

    assert _descriptions(models["CUSTOMER_H"]) == ["Our customers"]
    assert not _descriptions(models["CUSTOMER_PIT"])
    # The columns are still listed, with their tests
    assert "hk_customer_h" in _columns(models["CUSTOMER_H"])
    assert _tested_columns({"x": {"models": [models["CUSTOMER_H"]]}})["CUSTOMER_H"]


def test_default_descriptions_are_written_by_default(project, tmp_path):
    hub = _models(_generate(project, tmp_path))["CUSTOMER_H"]

    assert _columns(hub)["ldts"]["description"] == "Load date timestamp"


# -- D56: each test on or off ----------------------------------------------------


def _tests(model: dict, column: str) -> list:
    return _columns(model)[column].get("data_tests", [])


def test_a_test_turned_off_is_left_out_and_the_others_stay(project, tmp_path):
    models = _models(
        _generate(
            project,
            tmp_path,
            tests={"hash_key_not_null": False, "parent_key_relationships": False},
        )
    )

    assert _tests(models["CUSTOMER_H"], "hk_customer_h") == ["unique"]
    assert _tests(models["CUSTOMER_H"], "CUSTOMER_ID") == ["not_null"]
    assert "data_tests" not in _columns(models["CUSTOMER_PIT"])["hk_customer_h"]
    assert _tests(models[_satellite_model(project, "v0")], "hk_customer_h") == [
        "not_null"
    ]


def test_a_column_without_tests_gets_no_data_tests_key(project, tmp_path):
    models = _models(
        _generate(
            project,
            tmp_path,
            tests={"parent_key_not_null": False, "parent_key_relationships": False},
        )
    )

    assert (
        "data_tests"
        not in _columns(models[_satellite_model(project, "v0")])["hk_customer_h"]
    )


def test_generate_tests_off_still_turns_every_test_off(project, tmp_path):
    files = _generate(
        project, tmp_path, generate_tests=False, tests={"hash_key_unique": True}
    )

    assert not any(_tested_columns(files).values())


def test_the_settings_keys_are_the_generated_tests():
    from engine.services.config_schema import OutputConfiguration
    from pydantic import ValidationError

    assert OutputConfiguration(tests={"hash_key_not_null": False}).tests
    with pytest.raises(ValidationError):
        OutputConfiguration(tests={"hash_key_maybe": False})


def _render(template: str, **context) -> dict:
    from engine.services.generation.template_resolver import (
        build_jinja_environment,
        bundled_templates,
    )
    from jinja2 import FileSystemLoader

    (path,) = (
        t.path
        for t in bundled_templates("dbt")
        if (t.entity_type, t.template_type) == (template, "yaml")
    )
    environment = build_jinja_environment(FileSystemLoader(str(path.parent)))
    return yaml.safe_load(environment.get_template(path.name).render(**context))


LINK = {
    "link_name": "order_customer_l",
    "link_type": "standard",
    "hashkey": {"hashkey_name": "hk_order_customer_l"},
    "foreign_hashkeys": ["hk_order_h", "hk_customer_h"],
    "hub_references": [
        {"hub_name": "order_h", "hub_hashkey": "hk_order_h"},
        {"hub_name": "customer_h", "hub_hashkey": "hk_customer_h"},
    ],
    "dependent_child_keys": [],
    "payload_columns": [],
    "column_descriptions": {},
}


def test_a_links_foreign_keys_tests_are_set_one_by_one():
    (link,) = _render(
        "link_standard",
        **LINK,
        generated_tests={"foreign_key_relationships": False},
    )["models"]

    assert _tests(link, "hk_order_h") == ["not_null"]
    assert _tests(link, "hk_order_customer_l") == ["unique", "not_null"]

    (link,) = _render(
        "link_standard", **LINK, generated_tests={"foreign_key_not_null": False}
    )["models"]

    assert _tests(link, "hk_order_h") == [
        {"relationships": {"to": "ref('order_h')", "field": "hk_order_h"}}
    ]


@pytest.mark.parametrize(
    "keys, unique", [(["CODE"], True), (["CODE", "VERSION"], False)]
)
def test_a_reference_hubs_key_is_unique_only_where_it_is_the_one_key(keys, unique):
    (hub,) = _render(
        "hub_reference",
        hub_name="nace_rh",
        business_key_columns=keys,
        column_descriptions={},
    )["models"]

    assert ("unique" in _tests(hub, "CODE")) is unique
    assert "not_null" in _tests(hub, "CODE")


@pytest.mark.parametrize(
    "satellite_type, listed",
    [("standard", False), ("multi_active", True), ("reference", True)],
)
def test_only_sat_v1_leaves_the_payload_out(satellite_type, listed):
    # ma_sat_v1 and ref_sat_v1 take no include_payload: they always write it
    (view,) = _render(
        "satellite_v1",
        v1_name="customer_s_v1",
        satellite_type=satellite_type,
        parent_entity="customer_h",
        parent_hashkey="hk_customer_h",
        hashdiff_name="hd_customer_s",
        columns=[{"source_column": "NAME"}],
        v1_include_payload=False,
    )["models"]

    assert ("NAME" in [column["name"] for column in view["columns"]]) is listed


# -- Migration 0041 ----------------------------------------------------------------


def _migration():
    return importlib.import_module(
        "engine.migrations.0041_refresh_templates_yaml_columns_tests"
    )


def _content_hash(content: str) -> str:
    return importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash(content)


def test_every_entry_is_a_bundled_template_and_now_superseded(django_setup):
    from engine.services.generation.template_resolver import bundled_templates

    bundled = {
        ("dbt", t.entity_type, t.template_type): t for t in bundled_templates("dbt")
    }
    for key, hashes in _migration().BUNDLED_HASHES.items():
        assert key in bundled, key
        current = _content_hash(bundled[key].path.read_text(encoding="utf-8"))
        assert current not in hashes, f"{key} would be refreshed on every run"


def test_unedited_copies_are_refreshed_and_edited_ones_kept(
    django_setup, db, monkeypatch
):
    from django.apps import apps
    from engine.models.templates import ModelTemplate
    from engine.services.generation.template_resolver import bundled_templates

    module = _migration()
    old = "[# the hub YAML before 0041 #]\n"
    monkeypatch.setitem(
        module.BUNDLED_HASHES,
        ("dbt", "hub_standard", "yaml"),
        frozenset({_content_hash(old)}),
    )
    rows = [
        ModelTemplate.objects.create(
            name=name,
            framework="dbt",
            entity_type="hub_standard",
            sql_template_content="select 1\n",
            yaml_template_content=content,
        )
        for name, content in (("hub", old), ("hub (mine)", old + "# edited\n"))
    ]

    module.refresh_bundled_templates(apps, None)

    current = next(
        t.path.read_text(encoding="utf-8")
        for t in bundled_templates("dbt")
        if (t.entity_type, t.template_type) == ("hub_standard", "yaml")
    )
    unedited, edited = (
        ModelTemplate.objects.get(pk=row.pk).yaml_template_content for row in rows
    )
    assert unedited == current
    assert edited == old + "# edited\n"
