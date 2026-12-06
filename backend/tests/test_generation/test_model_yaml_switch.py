"""Whether a model gets its YAML file.

The project sets it per kind of model (``model_yaml``, a kind left out gets
its YAML); a model's own setting (``ModelOutput.generate_yaml``) wins. A model
without YAML gets no "YAML file is missing" warning.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_generation.test_model_outputs import _get, _store, build_project


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _generate(project, tmp_path: Path, **settings):
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions
    from engine.services.runtime_config import resolve_runtime_config

    config = resolve_runtime_config(project, None).with_settings(settings)
    return generate(
        project=project,
        output_type="dbt",
        output_path=tmp_path / "dbt",
        runtime_config=config,
        options=GenerationOptions(),
    )


def _files(tmp_path: Path, suffix: str) -> set[str]:
    return {path.stem for path in (tmp_path / "dbt").rglob(f"*{suffix}")}


def test_every_model_gets_its_yaml_by_default(project, tmp_path):
    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    assert _files(tmp_path, ".sql") - {"control_snap_v0", "control_snap_v1"} <= _files(
        tmp_path, ".yml"
    )


def test_the_project_turns_a_kind_of_models_yaml_off(project, tmp_path):
    report = _generate(
        project, tmp_path, model_yaml={"satellite_v1": False, "hub": False}
    )

    assert report.status == "success", report.issues
    yml = _files(tmp_path, ".yml")
    sql = _files(tmp_path, ".sql")
    assert {"CUSTOMER_S_v1", "CUSTOMER_H", "NATION_RH"} <= sql
    assert not {"CUSTOMER_S_v1", "CUSTOMER_H", "NATION_RH"} & yml
    # The others keep theirs
    assert {"CUSTOMER_S_v0", "CUSTOMER_PIT"} <= yml
    # Switched off on purpose: no warning about it
    assert not [i for i in report.issues if i.code == "render.template_not_found"]


def test_a_models_own_setting_wins(project, tmp_path):
    hub = _get("Hub", hub_physical_name="CUSTOMER_H")
    satellite = _get("Satellite", satellite_physical_name="CUSTOMER_S")
    _store("hub", hub, generate_yaml=True)
    _store("satellite_v0", satellite, generate_yaml=False)

    report = _generate(project, tmp_path, model_yaml={"hub": False})

    assert report.status == "success", report.issues
    yml = _files(tmp_path, ".yml")
    # On for this Hub though the project turns Hubs' YAML off
    assert "CUSTOMER_H" in yml
    assert "NATION_RH" not in yml
    # Off for this Satellite's v0 though the project leaves it on
    assert "CUSTOMER_S_v0" not in yml


def test_the_model_listing_reports_the_stored_setting(project):
    from engine.services.generation.preview import generated_models

    satellite = _get("Satellite", satellite_physical_name="CUSTOMER_S")
    _store("satellite_v1", satellite, generate_yaml=False)

    v1 = next(m for m in generated_models(satellite) if m.kind == "satellite_v1")
    assert "generate_yaml" in v1.stored


def test_config_yml_takes_model_yaml_per_kind():
    from pydantic import ValidationError

    from engine.services.config_schema import OutputConfiguration

    config = OutputConfiguration(model_yaml={"satellite_v1": False})
    assert config.model_yaml == {"satellite_v1": False}
    with pytest.raises(ValidationError):
        OutputConfiguration(model_yaml={"prestage": False})
