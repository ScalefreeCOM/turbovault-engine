"""Folder materializations of a kept dbt_project.yml (spec D57).

Generating into an existing dbt project keeps its dbt_project.yml. A model in
a folder it configures gets no layer settings in its config(): the folder's
apply. Where they build the model otherwise than its layer's materialization
says (another value, or none: a view), generation warns once per layer and
value, naming the folder that sets it and the models.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from engine.services.generation.project_yml import folder_setting

from tests.test_generation.test_model_outputs import _generate, _issues, build_project

pytestmark = pytest.mark.django_db

CODE = "render.project_materialization_differs"


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _existing_project(tmp_path: Path, raw_vault: str) -> Path:
    root = tmp_path / "dbt"
    root.mkdir()
    (root / "dbt_project.yml").write_text(
        textwrap.dedent(
            """
            name: outputs
            version: '2.0.0'
            profile: warehouse
            models:
              outputs:
                30_raw_vault:
            """
        ).lstrip()
        + textwrap.indent(textwrap.dedent(raw_vault).strip(), " " * 6)
        + "\n",
        encoding="utf-8",
    )
    (root / "packages.yml").write_text(
        "packages:\n  - package: ScalefreeCOM/datavault4dbt\n    version: 1.9.3\n",
        encoding="utf-8",
    )
    return root


def test_a_folder_with_another_materialization_is_reported(project, tmp_path):
    _existing_project(tmp_path, "+materialized: table")

    report = _generate(project, tmp_path)

    (issue,) = _issues(report, CODE)
    assert issue.severity == "warning"
    assert "as table, not incremental" in issue.message
    assert "'models/30_raw_vault' sets +materialized: table" in issue.message
    assert "'CUSTOMER_H'" in issue.message
    assert "raw_vault_materialization" in issue.message


def test_a_folder_without_a_materialization_builds_views(project, tmp_path):
    # It configures the folder (a schema), so its settings apply: none says
    # how to build the models, and dbt builds views
    _existing_project(tmp_path, "+schema: edw")

    report = _generate(project, tmp_path)

    (issue,) = _issues(report, CODE)
    assert "as view, not incremental" in issue.message
    # Named by the models' folders: where one is missing
    assert "no folder sets +materialized ('models/30_raw_vault" in issue.message


def test_a_folder_with_the_layers_materialization_is_fine(project, tmp_path):
    _existing_project(tmp_path, "+materialized: incremental")

    assert not _issues(_generate(project, tmp_path), CODE)


def test_a_value_dbt_computes_isnt_compared(project, tmp_path):
    _existing_project(
        tmp_path,
        "+materialized: \"{{ 'table' if target.name == 'ci' else 'incremental' }}\"",
    )

    assert not _issues(_generate(project, tmp_path), CODE)


def test_its_own_dbt_project_yml_is_never_reported(project, tmp_path):
    from engine.services.runtime_config import EngineRuntimeConfig

    config = EngineRuntimeConfig(
        project_name="outputs",
        dbt_project_models={"30_raw_vault": {"+materialized": "table"}},
    )

    assert not _issues(_generate(project, tmp_path, runtime_config=config), CODE)


@pytest.mark.parametrize(
    "folder, expected",
    [
        ("models/a/b", ("table", "models/a")),
        ("models/a/c", ("view", "models/a/c")),
        ("models/x", ("ephemeral", "models")),
    ],
)
def test_the_folder_setting_a_value_is_the_most_specific(folder, expected):
    block = {
        "+materialized": "ephemeral",
        "a": {"+materialized": "table", "c": {"+materialized": "view"}},
    }

    assert folder_setting(block, folder, "materialized") == expected


def test_without_a_value_the_model_path_is_named():
    assert folder_setting({"a": {"+schema": "x"}}, "models/a", "materialized") == (
        None,
        "models",
    )
