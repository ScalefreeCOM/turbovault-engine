"""The tests and column types in generated YAML.

- The project's "generate tests" setting (``generate_tests``) decides whether
  the models' YAML has tests. The templates used to ignore it.
- A Satellite's v1 view has no tests of its own: it repeats its v0 table,
  whose tests cover the same rows.
- A source column without a known type (a dbt project imported without its
  catalog) gets no ``data_type`` instead of an empty one.
- Migration 0029 refreshes unedited workspace copies of 0.25.0's templates.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
import yaml

from tests.test_generation.test_model_outputs import build_project

pytestmark = pytest.mark.django_db


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _generate(project, tmp_path: Path, **settings) -> dict[str, dict]:
    """The generated YAML files, parsed, by file name."""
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
    return {
        Path(a.path).name: yaml.safe_load(Path(a.path).read_text(encoding="utf-8"))
        for a in report.artifacts
        if a.path and a.path.endswith(".yml")
    }


def _tested_columns(files: dict[str, dict]) -> dict[str, list[str]]:
    """Columns with tests, by model."""
    return {
        model["name"]: [
            column["name"]
            for column in model.get("columns", [])
            if column.get("data_tests")
        ]
        for content in files.values()
        # dbt_project.yml's `models:` is a mapping of folder settings
        if isinstance((content or {}).get("models"), list)
        for model in content["models"]
    }


def test_models_have_tests_by_default(project, tmp_path):
    tested = _tested_columns(_generate(project, tmp_path))

    assert tested["CUSTOMER_H"] == ["hk_customer_h", "CUSTOMER_ID"]
    assert tested["CUSTOMER_PIT"]
    assert any(name.startswith("CUSTOMER_S") and cols for name, cols in tested.items())


def test_without_generate_tests_no_model_has_tests(project, tmp_path):
    files = _generate(project, tmp_path, generate_tests=False)

    tested = _tested_columns(files)
    assert "CUSTOMER_H" in tested  # the models are still described
    assert not any(tested.values()), tested


def test_a_satellites_v1_view_has_no_tests(project, tmp_path):
    from engine.models import Satellite
    from engine.services.export.model_outputs import ModelOutputs
    from engine.services.runtime_config import resolve_runtime_config

    outputs = ModelOutputs(project, resolve_runtime_config(project, None))
    satellite = Satellite.objects.get(satellite_physical_name="CUSTOMER_S")
    v0 = outputs.satellite_v0(satellite).model_name
    v1 = outputs.satellite_v1(satellite).model_name

    tested = _tested_columns(_generate(project, tmp_path))

    assert tested[v0] == ["hk_customer_h"]
    assert tested[v1] == []


def test_a_source_column_without_a_type_has_no_data_type(project, tmp_path):
    from engine.models import SourceColumn

    SourceColumn.objects.filter(source_column_physical_name="C_NAME").update(
        source_column_datatype=""
    )

    files = _generate(project, tmp_path)

    (source,) = files["source__crm.yml"]["sources"]
    columns = {
        column["name"]: column
        for table in source["tables"]
        if table["name"] == "CUSTOMER"
        for column in table["columns"]
    }
    assert "data_type" not in columns["C_NAME"]
    assert columns["C_ID"]["data_type"] == "VARCHAR"


# Migration 0029: unedited copies of 0.25.0's model YAML get the current ones.


def _migration():
    return importlib.import_module(
        "engine.migrations.0029_refresh_templates_tests_switch"
    )


def test_unedited_copies_of_0_25_0s_templates_are_refreshed(
    django_setup, db, monkeypatch
):
    from django.apps import apps
    from engine.models.templates import ModelTemplate
    from engine.services.generation.template_resolver import bundled_templates

    module = _migration()
    old = "[# 0.25.0's satellite v1 YAML #]\n"
    monkeypatch.setitem(
        module.BUNDLED_0_25_0_HASHES,
        ("dbt", "satellite_v1", "yaml"),
        frozenset(
            {
                module.importlib.import_module(
                    "engine.migrations.0027_refresh_templates_after_235"
                )._content_hash(old)
            }
        ),
    )
    rows = [
        ModelTemplate.objects.create(
            name=name,
            framework="dbt",
            entity_type="satellite_v1",
            sql_template_content="select 1\n",
            yaml_template_content=content,
        )
        for name, content in (("v1 (YAML)", old), ("v1 (mine)", old + "# edited\n"))
    ]

    module.refresh_bundled_templates(apps, None)

    current = next(
        t.path.read_text(encoding="utf-8")
        for t in bundled_templates("dbt")
        if (t.entity_type, t.template_type) == ("satellite_v1", "yaml")
    )
    unedited, edited = (
        ModelTemplate.objects.get(pk=row.pk).yaml_template_content for row in rows
    )
    assert unedited == current
    assert edited == old + "# edited\n"


def test_every_entry_is_a_bundled_template_and_now_superseded(django_setup):
    from engine.services.generation.template_resolver import bundled_templates

    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash
    bundled = {
        ("dbt", t.entity_type, t.template_type): t for t in bundled_templates("dbt")
    }
    for key, hashes in _migration().BUNDLED_0_25_0_HASHES.items():
        assert key in bundled, key
        current = content_hash(bundled[key].path.read_text(encoding="utf-8"))
        assert current not in hashes, f"{key} would be refreshed on every run"
