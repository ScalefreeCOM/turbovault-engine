"""
Satellite models for TurboVault Engine.

These models represent Data Vault satellites that capture descriptive attributes:
- Satellite: A Data Vault satellite attached to a hub or link
- SatelliteColumn: Columns within a satellite with delta detection and transformation options
"""

from __future__ import annotations

import uuid

from django.core.exceptions import ValidationError
from django.db import models

from engine.models.hubs import Hub
from engine.models.project import Project


class Satellite(models.Model):
    """
    Represents a Data Vault satellite entity.

    A satellite captures descriptive/context attributes for a hub or link.
    It can be standard, reference, non-historized, or multi-active.
    """

    class SatelliteType(models.TextChoices):
        STANDARD = "standard", "Standard"
        REFERENCE = "reference", "Reference"
        NON_HISTORIZED = "non_historized", "Non-Historized"
        MULTI_ACTIVE = "multi_active", "Multi-Active"

    satellite_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier of the satellite",
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="satellites",
        help_text="Project this satellite belongs to",
    )

    group = models.ForeignKey(
        "Group",
        on_delete=models.SET_NULL,
        related_name="satellites",
        blank=True,
        null=True,
        help_text="Optional group for organizing satellites into subfolders",
    )

    satellite_physical_name = models.CharField(
        max_length=255,
        help_text="Physical name of the satellite (e.g. sat_customer_details)",
    )

    satellite_type = models.CharField(
        max_length=20,
        choices=SatelliteType.choices,
        default=SatelliteType.STANDARD,
        help_text="Type of satellite",
    )

    # Polymorphic parent: exactly one must be set
    parent_hub = models.ForeignKey(
        Hub,
        on_delete=models.CASCADE,
        related_name="satellites",
        blank=True,
        null=True,
        help_text="Parent hub (if satellite belongs to a hub)",
    )

    parent_link = models.ForeignKey(
        "Link",
        on_delete=models.CASCADE,
        related_name="satellites",
        blank=True,
        null=True,
        help_text="Parent link (if satellite belongs to a link)",
    )

    source_table = models.ForeignKey(
        "SourceTable",
        on_delete=models.CASCADE,
        related_name="satellites",
        blank=True,
        null=True,
        help_text="Source table that feeds this satellite (all columns must come from this table)",
    )

    hashdiff_name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text=(
            "The stage's hash diff column for this satellite. Empty: the "
            "project's hashdiff naming pattern"
        ),
    )

    hashdiff_alias = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text=(
            "Name of the hash diff column inside the satellite, when it differs "
            "from the stage's (e.g. one uniform 'hashdiff' in every satellite)"
        ),
    )

    create_v1_view = models.BooleanField(
        blank=True,
        null=True,
        default=None,
        help_text=(
            "Whether the satellite gets a v1 view with load end dates. Empty: the "
            "project's setting"
        ),
    )

    v1_ledts_alias = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text=(
            "Load end date column of the v1 view. Empty: datavault4dbt's "
            "ledts_alias variable"
        ),
    )

    v1_add_is_current_flag = models.BooleanField(
        default=True,
        help_text="Whether the v1 view adds an is_current flag column",
    )

    v1_include_payload = models.BooleanField(
        default=True,
        help_text=(
            "Whether the v1 view includes the payload columns (standard and "
            "effectivity satellites)"
        ),
    )

    disable_hwm = models.BooleanField(
        default=False,
        help_text=(
            "Load without the high-water mark: every run reads all of the stage "
            "(datavault4dbt disable_hwm; not for non-historized satellites)"
        ),
    )

    description = models.TextField(
        blank=True,
        null=True,
        help_text="Optional description of the satellite, written to the generated dbt docs",
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the satellite was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the satellite was last updated"
    )

    class Meta:
        db_table = "satellite"
        unique_together = [["project", "satellite_physical_name"]]
        ordering = ["satellite_physical_name"]

    def clean(self) -> None:
        """Validate that exactly one parent is set (hub XOR link)."""
        super().clean()

        # Exactly one parent must be set (hub XOR link)
        if not (bool(self.parent_hub) ^ bool(self.parent_link)):
            raise ValidationError(
                "Satellite must have exactly one parent: either parent_hub OR parent_link, not both."
            )

        # A non-historized satellite keeps no history, so it has no hash diff
        if self.satellite_type == self.SatelliteType.NON_HISTORIZED and (
            self.hashdiff_name or self.hashdiff_alias
        ):
            raise ValidationError(
                {
                    "hashdiff_name": (
                        "A non-historized satellite has no hash diff: clear the "
                        "hash diff name and alias."
                    )
                }
            )

    def __str__(self) -> str:
        return self.satellite_physical_name


class SatelliteColumn(models.Model):
    """
    Represents a column within a satellite.

    Satellite columns map source columns to the satellite with options for:
    - Multi-active key designation
    - Delta detection inclusion/exclusion
    - Column renaming
    - Column transformation (a derived column in the stage)
    """

    satellite_column_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier of the satellite column",
    )

    satellite = models.ForeignKey(
        Satellite,
        on_delete=models.CASCADE,
        related_name="columns",
        help_text="Satellite this column belongs to",
    )

    staging_column = models.ForeignKey(
        "engine.StagingColumn",
        on_delete=models.CASCADE,
        related_name="satellite_columns",
        help_text="Unified staging column for this satellite column",
    )

    is_multi_active_key = models.BooleanField(
        default=False,
        help_text="If true, this column is part of the multi-active key (for multi-active satellites)",
    )

    include_in_delta_detection = models.BooleanField(
        default=True,
        help_text="If false, this column is excluded from hashdiff calculation",
    )

    target_column_name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Optional target column name (if different from source column name)",
    )

    target_column_transformation = models.TextField(
        blank=True,
        null=True,
        help_text="Optional transformation expression, applied in the stage as a derived column",
    )

    target_column_datatype = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Data type of the transformed value. Defaults to the source column's data type",
    )

    description = models.TextField(
        blank=True,
        null=True,
        help_text="Optional description of the column. Falls back to the source column's description",
    )

    column_sort_order = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Display/generation order of this column within the satellite "
            "(1-based, unique per satellite, auto-assigned on creation)."
        ),
    )

    hashdiff_sort_order = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Position of this column in the satellite's hash diff, where it "
            "differs from the column order (e.g. imported from a dbt project). "
            "Empty: hashed in column order, after the positioned columns"
        ),
    )

    class PayloadQuoting(models.TextChoices):
        NONE = "", "None"
        BRACKETS = "brackets", "Brackets: [name]"
        DOUBLE_QUOTES = "double_quotes", 'Double quotes: "name"'
        BACKTICKS = "backticks", "Backticks: `name`"

    payload_quoting = models.CharField(
        max_length=20,
        blank=True,
        default=PayloadQuoting.NONE,
        choices=PayloadQuoting.choices,
        help_text=(
            "Standard satellites: the quotes the payload writes around the "
            "column name, for a name that is a reserved word (from, to) on the "
            "warehouse. datavault4dbt's sat_v0 writes its payload as given on "
            "most warehouses; its other macros quote names themselves"
        ),
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the satellite column was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the satellite column was last updated"
    )

    class Meta:
        db_table = "satellite_column"
        unique_together = [
            ["satellite", "staging_column"],
            ["satellite", "column_sort_order"],
        ]
        ordering = ["satellite", "column_sort_order"]

    def save(self, *args, **kwargs) -> None:
        """Auto-assign column_sort_order if not yet set."""
        if self.column_sort_order is None:
            existing_max = (
                SatelliteColumn.objects.filter(satellite=self.satellite)
                .exclude(pk=self.pk)
                .aggregate(max_order=models.Max("column_sort_order"))["max_order"]
            )
            self.column_sort_order = (existing_max or 0) + 1
        super().save(*args, **kwargs)

    def clean(self) -> None:
        """Validate that staging column comes from satellite's source table."""
        super().clean()

        if self.staging_column and self.satellite:
            if self.staging_column.source_table != self.satellite.source_table:
                raise ValidationError(
                    {
                        "staging_column": f"Staging column must come from satellite's source table ({self.satellite.source_table.physical_table_name})"
                    }
                )

    def __str__(self) -> str:
        target = self.target_column_name or self.staging_column.physical_name
        return f"{self.satellite.satellite_physical_name}.{target}"
