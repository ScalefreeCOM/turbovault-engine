"""
Source metadata models for TurboVault Engine.

These models represent upstream source systems and their physical schemas:
- SourceSystem: A source database/schema
- SourceTable: A table within a source system: a physical table, or a
  pre-stage (a dbt model of the project that prepares data for a stage)
- SourceColumn: A column within a source table
"""

from __future__ import annotations

import uuid

from django.db import models

from engine.models.project import Project


class DeliveryMethod(models.TextChoices):
    """How a source delivers its data, for datavault4dbt's source_is_single_batch."""

    SINGLE_BATCH = "single_batch", "Single batch"
    MULTI_BATCH = "multi_batch", "Multi batch"


_DELIVERY_METHOD_HELP = (
    "single_batch: each load holds at most one version per key; multi_batch: a "
    "load may hold several (e.g. deltas over time). With the project's delivery "
    "method switch on, models loading only single-batch data use "
    "datavault4dbt's faster single-batch logic (source_is_single_batch). Empty "
    "inherits"
)


class SourceSystem(models.Model):
    """
    Represents a source system: a dbt source in generated projects.

    Identified by its name, unique in the project. Its tables live in its
    schema (and database); several systems may share a schema, as several
    dbt sources may.
    """

    source_system_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier of the source system",
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="source_systems",
        help_text="Project this source system belongs to",
    )

    schema_name = models.CharField(
        max_length=255, help_text="Schema name in the source system"
    )

    database_name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Optional database name (if applicable)",
    )

    name = models.CharField(
        max_length=255, help_text="Human-readable name for this source system"
    )

    description = models.TextField(
        blank=True,
        null=True,
        help_text="Optional description of the source system",
    )

    # The dbt source as a dbt project declares it (spec D48)
    dbt_source_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text=(
            "The source's name in dbt, as source() calls name it, where it "
            "differs from the lowercase name TurboVault derives (e.g. Webshop "
            "for the system Webshop). Written into the sources file and the stages' "
            "source_model"
        ),
    )

    sources_file = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text=(
            "The file declaring this dbt source, relative to the dbt project "
            "(e.g. models/sources/webshop.yml). Sources naming the same file "
            "are written into it together. Empty: TurboVault's sources folder "
            "and source__<name>.yml"
        ),
    )

    dbt_properties = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Further properties of the dbt source as its sources file has them "
            "(freshness, loaded_at_field, loader, meta, tags, quoting, config, "
            "...), written back as they are"
        ),
    )

    # Defaults for this system's tables. A table that sets none inherits
    # these; a system that sets none inherits the project's.
    record_source_value = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Record source of this system's tables that set none",
    )

    static_part_of_record_source = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Static part of the record source of this system's tables that set none",
    )

    load_date_value = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Load date of this system's tables that set none",
    )

    # Stage options of this system's tables that set none. Empty: the project's.
    include_source_columns = models.BooleanField(
        blank=True,
        null=True,
        default=None,
        help_text=(
            "Whether the stages of this system's tables pass all source columns "
            "on. Empty: the project's setting"
        ),
    )

    enable_ghost_records = models.BooleanField(
        blank=True,
        null=True,
        default=None,
        help_text=(
            "Whether the stages of this system's tables add ghost records. "
            "Empty: the project's setting"
        ),
    )

    delivery_method = models.CharField(
        max_length=20,
        choices=DeliveryMethod.choices,
        blank=True,
        null=True,
        help_text=_DELIVERY_METHOD_HELP,
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the source system was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the source system was last updated"
    )

    class Meta:
        db_table = "source_system"
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name"], name="source_system_name_per_project"
            )
        ]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class SourceTable(models.Model):
    """
    Represents a source table within a source system.

    Most are physical tables of the source system, which the stage reads as a
    dbt source. A pre-stage is a dbt model instead, one that prepares data the
    stage can't load directly (parsing JSON, pivoting, ...). The model belongs
    to the dbt project and its developers: TurboVault doesn't generate it, the
    stage reads it with ``ref()``. Columns, mappings, derived columns and
    prejoins work on both alike.

    Every table gets a stage unless ``generate_stage`` is off: a table only
    declared, such as a dbt source only a pre-stage reads (``reads`` records
    which), stays in sources.yml without a stage.

    Includes Data Vault-specific configuration such as record source values
    and load date expressions.
    """

    class TableType(models.TextChoices):
        PHYSICAL = "physical", "Physical table"
        PRESTAGE = "prestage", "Pre-stage"

    source_table_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier of the source table",
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="source_tables",
        help_text="Project this source table belongs to",
    )

    source_system = models.ForeignKey(
        SourceSystem,
        on_delete=models.CASCADE,
        related_name="tables",
        help_text="Source system this table belongs to",
    )

    physical_table_name = models.CharField(
        max_length=255,
        help_text=(
            "Physical name of the table in the source system (e.g. CUSTOMER). "
            "For a pre-stage, the name its model and stage are named after"
        ),
    )

    table_type = models.CharField(
        max_length=20,
        choices=TableType.choices,
        default=TableType.PHYSICAL,
        help_text=(
            "physical: a table of the source system, read as a dbt source. "
            "prestage: a dbt model of the project that prepares data for the "
            "stage; the dbt project maintains it"
        ),
    )

    generate_stage = models.BooleanField(
        default=True,
        help_text=(
            "Whether generation writes a stage for the table. Off: the table is "
            "only declared (sources.yml for a physical table), e.g. a dbt source "
            "only a pre-stage or a prejoin reads. Nothing may load from it then"
        ),
    )

    reads = models.ManyToManyField(
        "self",
        symmetrical=False,
        related_name="read_by",
        blank=True,
        help_text=(
            "For a pre-stage: the source tables its model reads, directly or "
            "through other models of the dbt project (lineage)"
        ),
    )

    alias = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Optional alias used in generated code/dbt models",
    )

    # The stage's ``rsrc`` and ``ldts``. Empty means "inherit": from the
    # source system, then the project, then the engine's defaults (see
    # ``engine.services.source_values``).
    record_source_value = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Record source: a column, SQL, or fixed text after a '!'. Empty inherits",
    )

    static_part_of_record_source = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Part of the record source that stays the same across loads. Empty inherits",
    )

    load_date_value = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Load date: a column or SQL. Empty inherits",
    )

    # Stage options. Empty inherits: from the source system, then the project.
    include_source_columns = models.BooleanField(
        blank=True,
        null=True,
        default=None,
        help_text=(
            "Whether the stage passes all source columns on (datavault4dbt's "
            "include_source_columns). Empty inherits"
        ),
    )

    enable_ghost_records = models.BooleanField(
        blank=True,
        null=True,
        default=None,
        help_text="Whether the stage adds ghost records. Empty inherits",
    )

    sequence_column = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text=(
            "Column holding a sequence number from the extraction "
            "(datavault4dbt's sequence)"
        ),
    )

    # Multi-active: the table delivers several rows per key that are active
    # at once (datavault4dbt's multi_active_config of the stage).
    multi_active_key = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            "Columns telling apart the rows active at once for one key "
            "(datavault4dbt's multi_active_key). Set: the table is "
            "multi-active. Empty: the stage takes the key of its multi-active "
            "satellite, if it has one"
        ),
    )

    multi_active_main_hashkey = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text=(
            "The hash key the rows are active for (datavault4dbt's "
            "main_hashkey_column). Empty: the parent hash key of the table's "
            "multi-active satellite"
        ),
    )

    kept_hashed_columns = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Hash keys and hash diffs the stage computes for dbt models outside "
            "TurboVault, in datavault4dbt's hashed_columns format; written into "
            "the stage unless an entity derives a column of that name. Set by "
            "the dbt import"
        ),
    )

    delivery_method = models.CharField(
        max_length=20,
        choices=DeliveryMethod.choices,
        blank=True,
        null=True,
        help_text=_DELIVERY_METHOD_HELP,
    )

    # The dbt source table as a dbt project declares it (spec D48)
    identifier = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text=(
            "The table's name in the warehouse where it differs from its name "
            "(dbt's identifier): dbt reads this table for it"
        ),
    )

    dbt_properties = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Further properties of the dbt source table as its sources file "
            "has them (freshness, loaded_at_field, meta, tags, quoting, "
            "external, ...), written back as they are"
        ),
    )

    data_tests = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            "The table's dbt tests in the sources file, as written there (e.g. "
            "[{'dbt_utils.expression_is_true': {'arguments': {'expression': "
            "'amount >= 0'}}}])"
        ),
    )

    description = models.TextField(
        blank=True,
        null=True,
        help_text="Optional description of the source table, written to the generated dbt docs",
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the source table was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the source table was last updated"
    )

    class Meta:
        db_table = "source_table"
        unique_together = [["source_system", "physical_table_name"]]
        ordering = ["physical_table_name"]

    @property
    def is_prestage(self) -> bool:
        """Whether this table is a pre-stage, i.e. a dbt model."""
        return self.table_type == self.TableType.PRESTAGE

    def __str__(self) -> str:
        return self.physical_table_name


class SourceColumn(models.Model):
    """
    Represents a single column in a source table.

    Used throughout the domain model for mapping to hubs, links, and satellites.
    """

    source_column_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier of the source column",
    )

    source_table = models.ForeignKey(
        SourceTable,
        on_delete=models.CASCADE,
        related_name="columns",
        help_text="Source table this column belongs to",
    )

    source_column_physical_name = models.CharField(
        max_length=255, help_text="Physical column name in the source table"
    )

    source_column_datatype = models.CharField(
        max_length=255, help_text="Logical or physical data type of the column"
    )

    description = models.TextField(
        blank=True,
        null=True,
        help_text="Optional description of the column. Raw Vault columns loaded from it inherit it unless they set their own",
    )

    is_missing = models.BooleanField(
        default=False,
        help_text=(
            "The column no longer exists in the source: the stage adds it with "
            "NULL values of its data type (datavault4dbt's missing_columns), so "
            "mappings, hash diffs and payloads keep working"
        ),
    )

    data_tests = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            "The column's dbt tests in the sources file, as written there "
            "(e.g. ['not_null', {'accepted_values': {'values': ['a', 'b']}}])"
        ),
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the source column was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the source column was last updated"
    )

    class Meta:
        db_table = "source_column"
        unique_together = [["source_table", "source_column_physical_name"]]
        ordering = ["source_column_physical_name"]

    def __str__(self) -> str:
        return f"{self.source_table.physical_table_name}.{self.source_column_physical_name}"
