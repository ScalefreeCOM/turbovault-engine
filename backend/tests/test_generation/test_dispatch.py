"""dispatch for datavault4dbt in the generated dbt_project.yml.

The setting ``datavault4dbt_dispatch`` lists the packages dbt searches for
datavault4dbt's macros before datavault4dbt: the project, and packages with
their own versions of them. Empty, no dispatch is written: dbt searches the
project first anyway. Set, it replaces an imported dispatch for datavault4dbt
and keeps the other namespaces'.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.test_generation.test_model_outputs import build_project

pytestmark = pytest.mark.django_db


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _dbt_project_yml(project, tmp_path: Path, **settings) -> dict:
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
    return yaml.safe_load((tmp_path / "dbt" / "dbt_project.yml").read_text("utf-8"))


def test_without_the_setting_no_dispatch_is_written(project, tmp_path):
    assert "dispatch" not in _dbt_project_yml(project, tmp_path)


def test_the_search_order_is_written(project, tmp_path):
    written = _dbt_project_yml(
        project, tmp_path, datavault4dbt_dispatch=["outputs", "company_macros"]
    )

    assert written["dispatch"] == [
        {
            "macro_namespace": "datavault4dbt",
            "search_order": ["outputs", "company_macros", "datavault4dbt"],
        }
    ]


def test_it_replaces_an_imported_dispatch_for_datavault4dbt(project, tmp_path):
    imported = {
        "dispatch": [
            {"macro_namespace": "dbt_utils", "search_order": ["x", "dbt_utils"]},
            {
                "macro_namespace": "datavault4dbt",
                "search_order": ["old", "datavault4dbt"],
            },
        ]
    }

    written = _dbt_project_yml(
        project,
        tmp_path,
        dbt_project_settings=imported,
        datavault4dbt_dispatch=["outputs"],
    )

    assert written["dispatch"] == [
        {"macro_namespace": "dbt_utils", "search_order": ["x", "dbt_utils"]},
        {
            "macro_namespace": "datavault4dbt",
            "search_order": ["outputs", "datavault4dbt"],
        },
    ]
