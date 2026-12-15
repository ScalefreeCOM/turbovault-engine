"""Relationships tests and quoted payload names in generated models.

- With tests on (``generate_tests``), a Link's foreign hash keys get a
  relationships test on their Hub's hash key, a satellite's parent hash key
  one on its parent (a reference satellite's reference keys on the reference
  Hub's columns). ``output.test_arguments`` places their arguments: top-level
  (every dbt version) or under ``arguments:`` (dbt 1.12+).
- A standard satellite writes a payload name in the quotes its column's
  ``payload_quoting`` names (spec D49); a reserved word without is warned
  about (``SAT_005``), a template copy that doesn't write them is outdated.
- Migration 0039 refreshes unedited workspace copies of the changed templates.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
import yaml

from tests.imports.dbt.test_dbt_mapping import import_shop, shop
from tests.test_generation.test_model_outputs import build_project

pytestmark = pytest.mark.django_db


def _generate(project, tmp_path: Path, **settings):
    from engine.services.generation import generate
    from engine.services.runtime_config import resolve_runtime_config

    config = resolve_runtime_config(project, None).with_settings(settings)
    report = generate(
        project=project,
        output_type="dbt",
        output_path=tmp_path / "dbt",
        runtime_config=config,
    )
    assert report.status in ("success", "partial_success"), report.issues
    return report


def _models(report) -> dict[str, dict]:
    """The generated models' YAML entries, by model name."""
    return {
        model["name"]: model
        for artifact in report.artifacts
        if artifact.path and artifact.path.endswith(".yml")
        for content in [yaml.safe_load(Path(artifact.path).read_text("utf-8"))]
        if isinstance((content or {}).get("models"), list)
        for model in content["models"]
    }


def _tests(model: dict, column: str) -> list:
    return next(c for c in model["columns"] if c["name"] == column).get(
        "data_tests", []
    )


@pytest.fixture
def imported_shop(django_setup, db, tmp_path):
    from engine.models import Project

    project = Project.objects.create(name="shop")
    result = import_shop(project, shop(tmp_path))
    assert result.status != "failed", result.issues
    return project


def test_links_and_satellites_test_their_references(imported_shop, tmp_path):
    models = _models(_generate(imported_shop, tmp_path))

    link = models["order_customer_l"]
    assert _tests(link, "hk_order_h") == [
        "not_null",
        {"relationships": {"to": "ref('order_h')", "field": "hk_order_h"}},
    ]
    assert _tests(link, "hk_customer_h") == [
        "not_null",
        {"relationships": {"to": "ref('customer_h')", "field": "hk_customer_h"}},
    ]
    satellite = models["customer_s_v0"]
    assert _tests(satellite, "hk_customer_h") == [
        "not_null",
        {"relationships": {"to": "ref('customer_h')", "field": "hk_customer_h"}},
    ]


def test_nested_test_arguments_go_under_arguments(imported_shop, tmp_path):
    models = _models(_generate(imported_shop, tmp_path, test_arguments="nested"))

    assert _tests(models["customer_s_v0"], "hk_customer_h")[1] == {
        "relationships": {
            "arguments": {"to": "ref('customer_h')", "field": "hk_customer_h"}
        }
    }


def test_without_generate_tests_there_are_no_relationships_tests(
    imported_shop, tmp_path
):
    models = _models(_generate(imported_shop, tmp_path, generate_tests=False))

    assert _tests(models["order_customer_l"], "hk_order_h") == []


def test_a_reference_satellite_tests_its_reference_keys(django_setup, db, tmp_path):
    project = build_project()

    models = _models(_generate(project, tmp_path))

    assert _tests(models["NATION_RS_v0"], "N_KEY") == [
        "not_null",
        {"relationships": {"to": "ref('NATION_RH')", "field": "N_KEY"}},
    ]


# -- quoted payload names (spec D49) -------------------------------------------


@pytest.fixture
def quoted_project(django_setup, db):
    from engine.models import SatelliteColumn

    project = build_project()
    column = SatelliteColumn.objects.get(
        satellite__satellite_physical_name="CUSTOMER_S"
    )
    column.payload_quoting = "brackets"
    column.save()
    return project, column.staging_column.physical_name


def test_a_standard_satellite_writes_its_payload_quoted(quoted_project, tmp_path):
    project, name = quoted_project

    report = _generate(project, tmp_path)

    sql = next(
        Path(a.path).read_text("utf-8")
        for a in report.artifacts
        if a.path
        and a.path.endswith(".sql")
        and "CUSTOMER_S" in Path(a.path).name
        and "v1" not in Path(a.path).name.lower()
    )
    assert f'- "[{name}]"' in sql
    assert "render.template_outdated" not in [issue.code for issue in report.issues]


def test_a_template_copy_without_quoting_is_outdated(quoted_project, tmp_path):
    from engine.models.templates import ModelTemplate
    from engine.services.generation.template_resolver import bundled_templates

    project, name = quoted_project
    sql, yml = (
        next(
            t.path.read_text("utf-8")
            for t in bundled_templates("dbt")
            if (t.entity_type, t.template_type) == ("satellite_standard", kind)
        )
        for kind in ("sql", "yaml")
    )
    ModelTemplate.objects.create(
        name="satellite (before quoting)",
        framework="dbt",
        entity_type="satellite_standard",
        sql_template_content=sql.replace(
            " | quote_identifier(col.payload_quoting)", ""
        ),
        yaml_template_content=yml,
        is_active=True,
    )

    report = _generate(project, tmp_path)

    (warning,) = [i for i in report.issues if i.code == "render.template_outdated"]
    assert f"'[{name}]'" in warning.message


def test_a_reserved_word_without_quoting_is_warned_about():
    from engine.services.export.models import SatelliteColumnDef, SatelliteDefinition
    from engine.services.generation.validators import _validate_satellite

    def satellite(quoting: str) -> SatelliteDefinition:
        return SatelliteDefinition(
            satellite_name="contract_s",
            satellite_type="standard",
            parent_entity="contract_h",
            parent_entity_type="hub",
            parent_hashkey="hk_contract_h",
            source_table="contract",
            source_system="crm",
            stage_name="stg__crm__contract",
            hashdiff_name="hd_contract_s",
            columns=[
                SatelliteColumnDef(source_column="from", payload_quoting=quoting),
                SatelliteColumnDef(source_column="NOTE"),
            ],
        )

    (warning,) = [
        issue
        for issue in _validate_satellite(satellite("")).warnings
        if issue.code == "SAT_005"
    ]
    assert "'from' is an SQL reserved word" in warning.message
    assert not [
        issue
        for issue in _validate_satellite(satellite("brackets")).warnings
        if issue.code == "SAT_005"
    ]


# -- migration 0039 ------------------------------------------------------------


def _migration():
    return importlib.import_module(
        "engine.migrations.0039_refresh_templates_quoting_relationships"
    )


def test_every_entry_is_a_bundled_template_and_now_superseded(django_setup):
    from engine.services.generation.template_resolver import bundled_templates

    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash
    bundled = {
        ("dbt", t.entity_type, t.template_type): t for t in bundled_templates("dbt")
    }
    for key, hashes in _migration().BUNDLED_HASHES.items():
        assert key in bundled, key
        current = content_hash(bundled[key].path.read_text(encoding="utf-8"))
        assert current not in hashes, f"{key} would be refreshed on every run"


def test_unedited_copies_are_refreshed(django_setup, db, monkeypatch):
    from django.apps import apps
    from engine.models.templates import ModelTemplate
    from engine.services.generation.template_resolver import bundled_templates

    module = _migration()
    old = "[# 0.28's link YAML #]\n"
    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash
    monkeypatch.setitem(
        module.BUNDLED_HASHES,
        ("dbt", "link_standard", "yaml"),
        frozenset({content_hash(old)}),
    )
    rows = [
        ModelTemplate.objects.create(
            name=name,
            framework="dbt",
            entity_type="link_standard",
            sql_template_content="select 1\n",
            yaml_template_content=content,
        )
        for name, content in (("link", old), ("link (mine)", old + "# edited\n"))
    ]

    module.refresh_bundled_templates(apps, None)

    current = next(
        t.path.read_text(encoding="utf-8")
        for t in bundled_templates("dbt")
        if (t.entity_type, t.template_type) == ("link_standard", "yaml")
    )
    unedited, edited = (
        ModelTemplate.objects.get(pk=row.pk).yaml_template_content for row in rows
    )
    assert unedited == current
    assert edited == old + "# edited\n"
