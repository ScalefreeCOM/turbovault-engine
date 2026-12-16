"""
Service for managing StagingColumn synchronization.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextvars import ContextVar

from engine.models.derived_column import DerivedColumn
from engine.models.prejoin import PrejoinExtractionColumn
from engine.models.project import Project
from engine.models.source_metadata import SourceColumn
from engine.models.staging import StagingColumn
from engine.services.bulk import insert_rows

# Set while `insert_source_columns` runs: it writes the staging columns itself,
# so the signal of each source column it inserts doesn't.
_written_together: ContextVar[bool] = ContextVar("_written_together", default=False)


def insert_source_columns(columns: Sequence[SourceColumn]) -> list[StagingColumn]:
    """Insert new source columns and the staging column of each, all at once.

    Returns the staging columns, in the order of ``columns``. A wide table costs
    two statements instead of several per column.
    """
    token = _written_together.set(True)
    try:
        insert_rows(SourceColumn, columns)
    finally:
        _written_together.reset(token)
    staging = [_new_staging_column(column) for column in columns]
    insert_rows(StagingColumn, staging)
    return staging


def sync_saved_column(
    column: SourceColumn | PrejoinExtractionColumn | DerivedColumn, *, created: bool
) -> None:
    """Give a column that was just saved its staging column."""
    if _written_together.get():
        return
    if created:
        # A new column has none yet, so there is nothing to look for.
        _new_staging_column(column).save()
    else:
        get_or_create_staging_column(column)


def _new_staging_column(
    column: SourceColumn | PrejoinExtractionColumn | DerivedColumn,
) -> StagingColumn:
    """The unsaved staging column of ``column``."""
    if isinstance(column, SourceColumn):
        return StagingColumn(
            project_id=column.source_table.project_id,
            source_table=column.source_table,
            source_column=column,
        )
    if isinstance(column, PrejoinExtractionColumn):
        # Prejoin columns are logically associated with the source_table of their
        # prejoin definition
        return StagingColumn(
            project_id=column.prejoin.project_id,
            source_table=column.prejoin.source_table,
            prejoin_column=column,
        )
    if isinstance(column, DerivedColumn):
        return StagingColumn(
            project_id=column.project_id,
            source_table=column.source_table,
            derived_column=column,
        )
    raise ValueError(f"Unsupported column type: {type(column)}")


def get_or_create_staging_column(
    column_instance: SourceColumn | PrejoinExtractionColumn | DerivedColumn,
) -> StagingColumn:
    """
    Ensures a StagingColumn exists for the given SourceColumn,
    PrejoinExtractionColumn or DerivedColumn.
    """
    new = _new_staging_column(column_instance)
    # Without the project: the source table implies it, and a lookup by project is
    # one Postgres may answer by reading every staging column the project has.
    staging_col, _ = StagingColumn.objects.get_or_create(
        source_table_id=new.source_table_id,
        source_column_id=new.source_column_id,
        prejoin_column_id=new.prejoin_column_id,
        derived_column_id=new.derived_column_id,
        defaults={"project_id": new.project_id},
    )
    return staging_col


def sync_staging_columns(project: Project) -> None:
    """
    Synchronizes all SourceColumns, PrejoinExtractionColumns and DerivedColumns
    for a project into the StagingColumn unified entity.
    """
    # Sync SourceColumns
    for col in SourceColumn.objects.filter(source_table__project=project):
        get_or_create_staging_column(col)

    # Sync PrejoinExtractionColumns
    for col in PrejoinExtractionColumn.objects.filter(prejoin__project=project):
        get_or_create_staging_column(col)

    for col in DerivedColumn.objects.filter(project=project):
        get_or_create_staging_column(col)
