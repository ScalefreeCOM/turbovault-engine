"""A Hub's source_models name the keys only where a stage names them differently.

datavault4dbt takes the Hub's ``business_keys`` (a Reference Hub's ``ref_keys``)
for a source that names none, so a source whose stage columns are called like
the Hub's keys needs no ``bk_columns`` (``ref_keys``) of its own.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_generation.test_model_outputs import _generate, _read, build_project


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _model(tmp_path: Path, name: str) -> str:
    (path,) = (tmp_path / "dbt").rglob(f"{name}.sql")
    return _read(path)


def _yaml_metadata(sql: str) -> str:
    return sql.split("{%- set yaml_metadata -%}")[1].split("{%- endset -%}")[0]


def test_a_source_naming_the_keys_differently_keeps_its_bk_columns(project, tmp_path):
    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    # CUSTOMER_H's key CUSTOMER_ID is the stage's C_ID
    metadata = _yaml_metadata(_model(tmp_path, "CUSTOMER_H"))
    assert "bk_columns:\n          - C_ID" in metadata
    assert "business_keys:\n    - CUSTOMER_ID" in metadata


def test_a_source_naming_the_keys_like_the_hub_names_none(project, tmp_path):
    from engine.models import HubColumn

    HubColumn.objects.filter(column_name="CUSTOMER_ID").update(column_name="C_ID")

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    metadata = _yaml_metadata(_model(tmp_path, "CUSTOMER_H"))
    assert "bk_columns" not in metadata
    assert "business_keys:\n    - C_ID" in metadata


def test_a_reference_hub_names_its_ref_keys_once(project, tmp_path):
    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    # NATION_RH's reference key N_KEY is the stage's N_KEY
    metadata = _yaml_metadata(_model(tmp_path, "NATION_RH"))
    assert metadata.count("ref_keys:") == 1
    assert "ref_keys:\n    - N_KEY" in metadata


# Migration 0032: unedited copies of the 0.25/0.26 Hub models get the current ones.


def _content_hash(content: str) -> str:
    import importlib

    return importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash(content)


def test_unedited_copies_of_the_previous_hub_models_are_refreshed(
    django_setup, db, monkeypatch
):
    import importlib

    from django.apps import apps
    from engine.models.templates import ModelTemplate
    from engine.services.generation.template_resolver import bundled_templates

    module = importlib.import_module(
        "engine.migrations.0032_refresh_templates_hub_source_keys"
    )
    old = "[# 0.26.0's hub #]\n"
    monkeypatch.setitem(
        module.BUNDLED_HASHES,
        ("dbt", "hub_standard", "sql"),
        frozenset({_content_hash(old)}),
    )
    rows = [
        ModelTemplate.objects.create(
            name=name,
            framework="dbt",
            entity_type="hub_standard",
            sql_template_content=content,
            yaml_template_content="version: 2\n",
        )
        for name, content in (("hub (SQL)", old), ("hub (mine)", old + "-- edited\n"))
    ]

    module.refresh_bundled_templates(apps, None)

    current = next(
        t.path.read_text(encoding="utf-8")
        for t in bundled_templates("dbt")
        if (t.entity_type, t.template_type) == ("hub_standard", "sql")
    )
    unedited, edited = (
        ModelTemplate.objects.get(pk=row.pk).sql_template_content for row in rows
    )
    assert unedited == current
    assert edited == old + "-- edited\n"


def test_the_superseded_hub_models_are_bundled_and_no_longer_current(django_setup):
    import importlib

    from engine.services.generation.template_resolver import bundled_templates

    module = importlib.import_module(
        "engine.migrations.0032_refresh_templates_hub_source_keys"
    )
    bundled = {
        ("dbt", t.entity_type, t.template_type): _content_hash(
            t.path.read_text(encoding="utf-8")
        )
        for t in bundled_templates("dbt")
    }
    for key, hashes in module.BUNDLED_HASHES.items():
        assert key in bundled
        assert bundled[key] not in hashes
