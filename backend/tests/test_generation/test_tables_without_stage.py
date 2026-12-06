"""Source tables without a stage (``generate_stage`` off, spec D37).

Such a table is only declared: sources.yml lists it, and generation writes
no stage for it. Nothing may load from it: validation refuses a Hub, Link or
Satellite that does (``validate.stage.not_generated``).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.test_generation.test_model_outputs import _generate, build_project


@pytest.fixture
def project(django_setup, db):
    return build_project()


def _declared(output: Path) -> set[str]:
    tables: set[str] = set()
    for path in output.rglob("*.yml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for source in data.get("sources") or []:
            tables |= {f"{source['name']}.{t['name']}" for t in source["tables"]}
    return tables


def _without_stage(project, name: str, *columns: str):
    from engine.models import SourceColumn, SourceSystem, SourceTable

    table = SourceTable.objects.create(
        project=project,
        source_system=SourceSystem.objects.get(project=project, name="CRM"),
        physical_table_name=name,
        generate_stage=False,
    )
    for column in columns:
        SourceColumn.objects.create(
            source_table=table,
            source_column_physical_name=column,
            source_column_datatype="VARCHAR",
        )
    return table


def test_a_table_without_a_stage_is_only_declared(project, tmp_path):
    _without_stage(project, "REGION", "R_KEY", "R_NAME")

    report = _generate(project, tmp_path)

    assert report.status == "success", report.issues
    output = tmp_path / "dbt"
    models = {path.stem.lower() for path in output.rglob("*.sql")}
    assert "stg__crm__customer" in models
    assert not [name for name in models if "region" in name]
    assert {"crm.CUSTOMER", "crm.REGION"} <= _declared(output)


def test_nothing_may_load_from_a_table_without_a_stage(project, tmp_path):
    from engine.models import SourceTable

    SourceTable.objects.filter(project=project, physical_table_name="CUSTOMER").update(
        generate_stage=False
    )

    report = _generate(project, tmp_path)

    refused = {
        (issue.entity.type, issue.entity.name): issue
        for issue in report.issues
        if issue.code == "validate.stage.not_generated"
    }
    assert set(refused) >= {("hub", "CUSTOMER_H"), ("satellite", "CUSTOMER_S")}
    issue = refused[("hub", "CUSTOMER_H")]
    assert issue.severity == "error"
    assert "'CRM.CUSTOMER', which has no stage" in issue.message
    assert "turn on the table's stage" in issue.message


def test_sqlmesh_writes_no_stage_for_it_either(project, tmp_path):
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions

    _without_stage(project, "REGION", "R_KEY", "R_NAME")

    report = generate(
        project=project,
        output_type="sqlmesh",
        output_path=tmp_path / "sqlmesh",
        options=GenerationOptions(),
    )

    assert report.status == "success", report.issues
    models = {path.stem.lower() for path in (tmp_path / "sqlmesh").rglob("*.py")}
    assert "stg__crm__customer" in models
    assert not [name for name in models if "region" in name]


def test_its_models_leave_the_stage_out(project):
    from engine.models import SourceTable
    from engine.services.generation.preview import generated_models, project_models

    region = _without_stage(project, "REGION", "R_KEY")
    prestage = _without_stage(project, "REGION_PREP", "R_KEY")
    prestage.table_type = SourceTable.TableType.PRESTAGE
    prestage.save()

    assert generated_models(region) == []
    # A pre-stage without a stage still names its model (prejoins ref() it)
    assert [m.kind for m in generated_models(prestage)] == ["prestage"]
    listed = {entity.entity_name for entity in project_models(project)}
    assert "REGION" not in listed
    assert "CUSTOMER" in listed
