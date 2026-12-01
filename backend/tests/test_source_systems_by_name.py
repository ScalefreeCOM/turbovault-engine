"""Source systems are identified by their name; several may share a schema.

A dbt project often reads several systems from one schema, one dbt source
each. TurboVault kept one system per schema (unique project, schema and
database), so a dbt import merged them. A system is now unique by its name:
imports match the project's systems by name, and a new name is a rename only
where that is unambiguous (one system in its schema, one new name for it).
Migration 0030 renames the names that weren't unique before.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.imports.dbt.test_dbt_mapping import (
    dv,
    import_shop,
    model,
    source,
    write_manifest,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def project(django_setup, db):
    from engine.models import Project

    return Project.objects.create(name="shop")


def _stage(system: str, table: str, key: str):
    return model(
        f"stg__{system}__{table}",
        dv(
            "stage",
            f"""
            source_model:
                {system}: {table}
            ldts: LOAD_TS
            rsrc: '!{system}'
            hashed_columns:
                hk_{table}_h:
                    - {key}
            """,
        ),
        folder="models/staging",
    )


def _hub(table: str, key: str, system: str):
    return model(
        f"{table}_h",
        dv(
            "hub",
            f"""
            hashkey: hk_{table}_h
            business_keys: [{key}]
            source_models: stg__{system}__{table}
            """,
        ),
    )


def _two_systems_in_one_schema(tmp_path: Path, crm: str = "crm") -> Path:
    """dbt sources crm and erp, both reading the schema raw."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    return write_manifest(
        tmp_path,
        [
            _stage(crm, "customer", "ID"),
            _hub("customer", "ID", crm),
            _stage("erp", "invoice", "INVOICE_NO"),
            _hub("invoice", "INVOICE_NO", "erp"),
        ],
        [
            source(crm, "customer", ["ID", "LOAD_TS"], schema="raw"),
            source("erp", "invoice", ["INVOICE_NO", "LOAD_TS"], schema="raw"),
        ],
    )


def _systems(project) -> dict[str, tuple[str, list[str]]]:
    from engine.models import SourceSystem

    return {
        system.name: (
            system.schema_name,
            sorted(system.tables.values_list("physical_table_name", flat=True)),
        )
        for system in SourceSystem.objects.filter(project=project)
    }


def test_two_dbt_sources_in_one_schema_are_two_systems(project, tmp_path):
    report = import_shop(project, _two_systems_in_one_schema(tmp_path))

    assert report.status == "success", report.issues
    assert _systems(project) == {
        "crm": ("raw", ["customer"]),
        "erp": ("raw", ["invoice"]),
    }
    # Imported again, nothing changes
    again = import_shop(project, _two_systems_in_one_schema(tmp_path))
    assert {e.action for e in again.plan.entities} == {"unchanged"}


def test_generation_writes_a_dbt_source_per_system(project, tmp_path):
    from engine.services.generation import generate

    import_shop(project, _two_systems_in_one_schema(tmp_path))

    report = generate(project=project, output_type="dbt", output_path=tmp_path / "out")

    assert report.status in ("success", "partial_success"), report.issues
    sources = {
        Path(a.path).name: yaml.safe_load(Path(a.path).read_text(encoding="utf-8"))
        for a in report.artifacts
        if a.path and Path(a.path).name.startswith("source__")
    }
    assert {
        name: (doc["sources"][0]["name"], doc["sources"][0]["schema"])
        for name, doc in sources.items()
    } == {
        "source__crm.yml": ("crm", "raw"),
        "source__erp.yml": ("erp", "raw"),
    }


def test_a_new_name_alone_in_its_schema_is_a_rename(project, tmp_path):
    from engine.models import SourceSystem, SourceTable

    import_shop(project, _two_systems_in_one_schema(tmp_path / "first"))
    SourceSystem.objects.filter(name="erp").update(schema_name="erp_raw")
    table = SourceTable.objects.get(physical_table_name="customer")

    # crm is now called sales, still alone in its schema raw
    report = import_shop(project, _two_systems_in_one_schema(tmp_path, crm="sales"))

    assert report.status == "success", report.issues
    systems = _systems(project)
    assert systems["sales"] == ("raw", ["customer"])
    assert "crm" not in systems
    assert SourceTable.objects.get(physical_table_name="customer").pk == table.pk


def test_a_new_name_in_a_schema_of_several_is_a_new_system(project, tmp_path):
    import_shop(project, _two_systems_in_one_schema(tmp_path / "first"))
    (tmp_path / "second").mkdir()
    sales_only = write_manifest(
        tmp_path / "second",
        [_stage("sales", "lead", "LEAD_ID"), _hub("lead", "LEAD_ID", "sales")],
        [source("sales", "lead", ["LEAD_ID", "LOAD_TS"], schema="raw")],
    )

    # crm and erp both read raw: the new name there may be either, or neither
    import_shop(project, sales_only)

    assert _systems(project) == {
        "crm": ("raw", ["customer"]),
        "erp": ("raw", ["invoice"]),
        "sales": ("raw", ["lead"]),
    }


def test_names_are_unique_in_a_project(project):
    from django.db import IntegrityError, transaction
    from engine.models import Project, SourceSystem

    SourceSystem.objects.create(project=project, name="crm", schema_name="raw")
    SourceSystem.objects.create(project=project, name="erp", schema_name="raw")
    other = Project.objects.create(name="other")
    SourceSystem.objects.create(project=other, name="crm", schema_name="raw")

    with pytest.raises(IntegrityError), transaction.atomic():
        SourceSystem.objects.create(project=project, name="crm", schema_name="x")


@pytest.mark.django_db(transaction=True)
def test_the_migration_renames_names_that_werent_unique(django_setup):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    before = [("engine", "0029_refresh_templates_tests_switch")]
    executor = MigrationExecutor(connection)
    executor.migrate(before)
    old = executor.loader.project_state(before).apps
    projects = old.get_model("engine", "Project")
    systems = old.get_model("engine", "SourceSystem")
    shop = projects.objects.create(name="shop")
    other = projects.objects.create(name="other")
    for schema in ("raw", "raw_v2", "raw_v3"):
        systems.objects.create(project=shop, name="CRM", schema_name=schema)
    systems.objects.create(project=shop, name="CRM (raw_v3)", schema_name="x")
    systems.objects.create(project=other, name="CRM", schema_name="raw")

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())

    from engine.models import SourceSystem

    names = {
        (s.project.name, s.schema_name): s.name
        for s in SourceSystem.objects.select_related("project")
    }
    assert names == {
        ("shop", "raw"): "CRM",
        ("shop", "raw_v2"): "CRM (raw_v2)",
        ("shop", "raw_v3"): "CRM (raw_v3) 2",
        ("shop", "x"): "CRM (raw_v3)",
        ("other", "raw"): "CRM",
    }
