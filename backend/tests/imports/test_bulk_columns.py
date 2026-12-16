"""Columns are inserted together, and nobody can tell from the result.

A table's columns and a Satellite's are most of what an import writes. They cost
a few statements per entity, however many there are, while every row still gets
its staging column, its sort order and the signals an embedding application
follows the models by.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from django.db import connection
from django.db.models.signals import post_save, pre_save
from django.test.utils import CaptureQueriesContext
from engine.models import (
    Project,
    SatelliteColumn,
    SourceColumn,
    SourceSystem,
    SourceTable,
    StagingColumn,
)
from engine.services.imports import ExcelSource, ImportOptions, import_metadata
from engine.services.staging_service import get_or_create_staging_column

pytestmark = pytest.mark.django_db


def _workbook(workbook_factory, satellite_columns, *, tables=("customer",), name="m"):
    """A Hub and a Satellite per table; ``satellite_columns`` are (name, target)."""
    sources = [
        [
            "source_system",
            "source_schema_physical_name",
            "source_table_physical_name",
            "source_table_identifier",
        ]
    ]
    hubs = [
        [
            "target_hub_table_physical_name",
            "hub_identifier",
            "target_primary_key_physical_name",
            "business_key_physical_name",
            "source_table_identifier",
            "source_column_physical_name",
        ]
    ]
    satellites = [
        [
            "target_satellite_table_physical_name",
            "parent_identifier",
            "source_table_identifier",
            "source_column_physical_name",
            "target_column_physical_name",
        ]
    ]
    for table in tables:
        sources.append(["crm", "crm_raw", table, f"crm.{table}"])
        hubs.append(
            [f"{table}_h", f"h_{table}", f"hk_{table}_h", "id", f"crm.{table}", "id"]
        )
        for column, target in satellite_columns:
            satellites.append(
                [f"{table}_s", f"h_{table}", f"crm.{table}", column, target]
            )
    return workbook_factory(
        {
            "source_data": sources,
            "standard_hub": hubs,
            "standard_satellite": satellites,
        },
        filename=f"{name}.xlsx",
    )


def _import(project, path, **options):
    return import_metadata(
        project=project,
        source=ExcelSource(path=path),
        options=ImportOptions(skip_snapshots=True, **options),
    )


def _plain(*names):
    return [(name, name) for name in names]


@contextmanager
def _receiver(signal, handler) -> Iterator[None]:
    signal.connect(handler, weak=False)
    try:
        yield
    finally:
        signal.disconnect(handler)


def test_more_columns_cost_no_more_statements(workbook_factory):
    def statements(count: int) -> int:
        project = Project.objects.create(name=f"P{count}")
        path = _workbook(
            workbook_factory,
            _plain(*(f"c{i}" for i in range(count))),
            name=f"w{count}",
        )
        connection.queries_log.clear()
        with CaptureQueriesContext(connection) as queries:
            report = _import(project, path)
        assert report.status == "success", report.issues
        assert SatelliteColumn.objects.filter(satellite__project=project).count() == (
            count
        )
        return len(queries)

    assert statements(40) == statements(4)


def test_each_column_has_its_one_staging_column(project, workbook_factory):
    _import(project, _workbook(workbook_factory, _plain("name", "phone")))

    table = SourceTable.objects.get(project=project)
    staging = StagingColumn.objects.filter(source_table=table, project=project)
    assert sorted(s.physical_name for s in staging) == ["id", "name", "phone"]
    assert {s.source_column_id for s in staging} == {c.pk for c in table.columns.all()}
    assert StagingColumn.objects.count() == 3

    # The Satellite uses them, in the order of the file.
    columns = SatelliteColumn.objects.filter(satellite__project=project)
    assert [
        (c.column_sort_order, c.staging_column.physical_name)
        for c in columns.order_by("column_sort_order")
    ] == [(1, "name"), (2, "phone")]


def test_columns_added_later_come_after_the_ones_there(project, workbook_factory):
    _import(project, _workbook(workbook_factory, _plain("name", "phone"), name="a"))
    report = _import(
        project,
        _workbook(workbook_factory, _plain("name", "phone", "mail", "fax"), name="b"),
    )

    assert report.status == "success", report.issues
    columns = SatelliteColumn.objects.filter(satellite__project=project)
    assert [
        c.staging_column.physical_name for c in columns.order_by("column_sort_order")
    ] == ["name", "phone", "mail", "fax"]
    assert StagingColumn.objects.filter(project=project).count() == 5


def test_a_column_named_twice_is_written_once(project, workbook_factory):
    # The second row changes a column that is still waiting to be inserted.
    report = _import(
        project,
        _workbook(
            workbook_factory,
            [("name", "name"), ("phone", "phone"), ("NAME", "full_name")],
        ),
    )

    assert report.status == "success", report.issues
    columns = SatelliteColumn.objects.filter(satellite__project=project)
    assert {
        c.staging_column.physical_name.lower(): c.target_column_name for c in columns
    } == {"name": "full_name", "phone": None}
    assert StagingColumn.objects.filter(project=project).count() == 3


def test_every_row_sends_the_signals_a_save_does(project, workbook_factory):
    before: list[tuple[type, bool]] = []
    after: list[tuple[type, bool, bool]] = []

    def saving(sender, instance, **kwargs):
        before.append((sender, instance._state.adding))

    def saved(sender, instance, created, raw, **kwargs):
        assert not raw
        stored = sender.objects.filter(pk=instance.pk).exists()
        after.append((sender, created, stored))

    with _receiver(pre_save, saving), _receiver(post_save, saved):
        _import(project, _workbook(workbook_factory, _plain("name", "phone")))

    for model, count in ((SourceColumn, 3), (StagingColumn, 3), (SatelliteColumn, 2)):
        assert before.count((model, True)) == count
        assert after.count((model, True, True)) == count


def test_a_table_that_cant_be_written_takes_its_columns_with_it(
    project, workbook_factory
):
    def refuse(sender, instance, **kwargs):
        if sender is SourceColumn and (
            instance.source_table.physical_table_name == "broken"
        ):
            raise RuntimeError("refused")

    path = _workbook(
        workbook_factory, _plain("name", "phone"), tables=("broken", "customer")
    )
    with _receiver(post_save, refuse):
        report = _import(project, path)

    assert report.status == "partial_success"
    tables = SourceTable.objects.filter(project=project)
    assert [t.physical_table_name for t in tables] == ["customer"]
    assert StagingColumn.objects.count() == SourceColumn.objects.count() == 3
    # Saving a column outside an import still gives it its staging column.
    column = SourceColumn.objects.create(
        source_table=tables[0], source_column_physical_name="fax"
    )
    assert StagingColumn.objects.filter(source_column=column).count() == 1


def test_a_staging_column_is_not_looked_up_by_project(project):
    # Postgres may answer that by reading every staging column of the project,
    # which made an import slower with each column it wrote.
    system = SourceSystem.objects.create(project=project, name="crm", schema_name="r")
    table = SourceTable.objects.create(
        project=project, source_system=system, physical_table_name="customer"
    )
    column = SourceColumn.objects.create(
        source_table=table, source_column_physical_name="id"
    )
    staging = StagingColumn.objects.get(source_column=column)

    connection.queries_log.clear()
    with CaptureQueriesContext(connection) as queries:
        assert get_or_create_staging_column(column) == staging
        column.save()

    assert StagingColumn.objects.count() == 1
    lookups = [q["sql"] for q in queries if 'FROM "staging_column"' in q["sql"]]
    assert lookups
    assert not [sql for sql in lookups if '"project_id" =' in sql.split(" WHERE ")[1]]
