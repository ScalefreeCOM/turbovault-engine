"""
Public type contracts for the import pipeline.

All callers (CLI, Studio, tests) should depend only on these types.
The internal pipeline stages exchange richer Python objects (see domain.py,
ir.py); these are the boundary types that get persisted in ImportRun.report
and shipped back to the Studio.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Source declaration (discriminated union by `type`)
# ---------------------------------------------------------------------------


class _SourceBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Path = Field(..., description="Filesystem path to the metadata source")
    display_name: str | None = Field(
        default=None,
        description="Optional human-readable name; defaults to path.name",
    )


class ExcelSource(_SourceBase):
    type: Literal["excel"] = "excel"


class SqliteSource(_SourceBase):
    type: Literal["sqlite"] = "sqlite"


class JsonSource(_SourceBase):
    type: Literal["json"] = "json"


class SourceMetadataSource(_SourceBase):
    """A versioned JSON document describing source-side metadata only.

    Contract used by external metadata producers (notably the Studio's
    live-database connector subsystem). Unlike ``JsonSource`` — which
    consumes a full ``ProjectExport`` of an existing TurboVault project —
    this format carries **only** source systems → tables → columns, so a
    ``merge`` import leaves hubs/links/satellites untouched.

    Schema: ``parsers.source_metadata.SourceMetadataV1``.
    """

    type: Literal["source_metadata"] = "source_metadata"


class IrisSource(_SourceBase):
    """The three-file IRiS export (Source / DataVault / Mappings workbooks).

    ``path`` points at the directory holding the ``Source_*`` / ``DataVault_*``
    / ``Mappings_*`` workbooks. The parser rebuilds a ``DomainModel`` directly,
    inverting the IRiS exporter. See ``parsers.iris.parse_iris``.
    """

    type: Literal["iris"] = "iris"


class DbtSource(_SourceBase):
    """A dbt project's artifacts: a datavault4dbt project to import.

    ``path`` is a dbt project folder (the import finds ``target/manifest.json``
    or ``manifest.json``, the catalog, ``dbt_project.yml`` and the package
    files in it) or a ``manifest.json`` file. Files given explicitly win over
    the ones found. The import reads files only: it never runs dbt or connects
    to a warehouse. See ``engine.services.imports.dbt``.
    """

    type: Literal["dbt"] = "dbt"
    catalog: Path | None = Field(
        default=None, description="catalog.json: column types (optional)"
    )
    dbt_project: Path | None = Field(
        default=None,
        description="dbt_project.yml: vars and folder settings (optional)",
    )
    packages: Path | None = Field(
        default=None,
        description=(
            "packages.yml, dependencies.yml or package-lock.yml: the "
            "datavault4dbt version (optional)"
        ),
    )
    import_descriptions: bool = Field(
        default=True, description="Import the descriptions of models and columns"
    )
    import_tags: bool = Field(default=True, description="Import the models' tags")
    import_business_vault: bool = Field(
        default=False,
        description=(
            "Import the Hubs, Links and Satellites of Business Vault folders "
            "(business_vault, bv, bdv, 40_business_vault, ...) too. Off: they "
            "stay in the dbt project; PITs, reference tables and snapshot "
            "controls are imported either way"
        ),
    )
    exclude_folders: list[str] = Field(
        default_factory=list,
        description=(
            "Folders of the dbt project whose models aren't imported, relative "
            "to the project (e.g. models/marts)"
        ),
    )
    keep_model_yaml: bool = Field(
        default=True,
        description=(
            "Keep the dbt project's YAML files for the models they describe: "
            "TurboVault writes no YAML file for those models (generate_yaml "
            "off), so their descriptions and tests stay. Off: TurboVault writes "
            "a YAML file per model, as for new models; the project's entries "
            "for them must then be removed"
        ),
    )


SourceInput = Annotated[
    ExcelSource
    | SqliteSource
    | JsonSource
    | SourceMetadataSource
    | IrisSource
    | DbtSource,
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------


ConflictStrategy = Literal["merge", "replace_all", "update_only"]
ErrorStrategy = Literal["fail_fast", "best_effort"]


class ImportOptions(BaseModel):
    """Caller-supplied knobs that shape pipeline behavior.

    Defaults are tuned for the most common user expectation: pull in as much
    of the file as is valid, skip the parts that aren't, and report exactly
    what was skipped. Callers that want strict all-or-nothing semantics can
    pass `error_strategy="fail_fast"`.
    """

    model_config = ConfigDict(extra="forbid")

    conflict_strategy: ConflictStrategy = "merge"
    error_strategy: ErrorStrategy = "best_effort"
    dry_run: bool = False
    skip_snapshots: bool = False
    allow_unknown_columns: bool = True


# ---------------------------------------------------------------------------
# Locations & references
# ---------------------------------------------------------------------------


EntityType = Literal[
    "project",
    "group",
    "source_system",
    "source_table",
    "source_column",
    "hub",
    "hub_column",
    "hub_source_mapping",
    "link",
    "link_column",
    "link_hub_reference",
    "link_hub_source_mapping",
    "link_source_mapping",
    "satellite",
    "satellite_column",
    "snapshot_control",
    "snapshot_control_logic",
    "reference_table",
    "reference_table_satellite_assignment",
    "pit",
    "prejoin",
    "prejoin_extraction_column",
    "staging_column",
]


PipelineStage = Literal[
    "parse",
    "validate",
    "resolve",
    "plan",
    "execute",
    "report",
]


# What happens to an entity. `update` means the import changed something on
# an entity that already exists; `unchanged` means it exists and already
# matches the source, so nothing is written.
PlanAction = Literal["create", "update", "unchanged", "delete", "skip"]
PLAN_ACTIONS: tuple[PlanAction, ...] = (
    "create",
    "update",
    "unchanged",
    "delete",
    "skip",
)


class IssueLocation(BaseModel):
    """Where in the source an issue was detected.

    Spreadsheets name a sheet, row and column. A dbt project names the node
    (``model.my_project.hub_customer``), its file and the macro parameter.
    """

    model_config = ConfigDict(extra="forbid")

    file: str | None = None
    sheet: str | None = None
    row: int | None = None
    column: str | None = None
    node_id: str | None = None
    parameter: str | None = None


class EntityRef(BaseModel):
    """Lightweight reference to a domain entity by type and name."""

    model_config = ConfigDict(extra="forbid")

    type: EntityType
    name: str
    parent: EntityRef | None = None


EntityRef.model_rebuild()


# ---------------------------------------------------------------------------
# Issues
# ---------------------------------------------------------------------------


Severity = Literal["error", "warning", "info"]


class Issue(BaseModel):
    """A single diagnostic produced anywhere in the pipeline."""

    model_config = ConfigDict(extra="forbid")

    severity: Severity
    code: str
    message: str
    stage: PipelineStage
    location: IssueLocation | None = None
    entity: EntityRef | None = None
    suggestion: str | None = None


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------


ChangeKind = Literal["changed", "added", "removed"]


class EntityChange(BaseModel):
    """One change the import makes to an existing entity.

    ``path`` locates it: pairs of (collection, key) down to a child row,
    followed by a field name for a changed value. An even-length path names a
    child row that was added or removed, e.g. ``["columns", "customer_id",
    "source_mappings", "orders.customer_no"]``; an odd-length one a field,
    e.g. ``["columns", "customer_id", "target_column_datatype"]`` or just
    ``["hub_hashkey_name"]``. Keys are raw names and may contain dots, so
    ``field`` (the path joined with dots) is for display only.
    """

    model_config = ConfigDict(extra="forbid")

    field: str
    before: Any = None
    after: Any = None
    path: list[str] | None = None
    kind: ChangeKind = "changed"


class PlannedEntity(BaseModel):
    """One entity in the plan with the action that would be taken."""

    model_config = ConfigDict(extra="forbid")

    ref: EntityRef
    action: PlanAction
    changes: list[EntityChange] = Field(default_factory=list)
    skip_reason: str | None = None


def _empty_action_counts() -> dict[str, int]:
    return dict.fromkeys(PLAN_ACTIONS, 0)


class PlanCounts(BaseModel):
    """Per-entity-type and total counts of planned actions."""

    model_config = ConfigDict(extra="forbid")

    by_entity_type: dict[str, dict[str, int]] = Field(default_factory=dict)
    totals: dict[str, int] = Field(default_factory=_empty_action_counts)

    def add(self, entity_type: str, action: PlanAction) -> None:
        bucket = self.by_entity_type.setdefault(entity_type, _empty_action_counts())
        bucket[action] = bucket.get(action, 0) + 1
        self.totals[action] = self.totals.get(action, 0) + 1

    @classmethod
    def from_entities(cls, entities: list[PlannedEntity]) -> PlanCounts:
        counts = cls()
        for entity in entities:
            counts.add(entity.ref.type, entity.action)
        return counts


# How far the plan got:
# - planned  : matched against the project only; an entity that exists is
#              `update` until the import has compared it field by field.
# - simulated: a dry run applied it and rolled back; every action is final.
# - applied  : the import wrote it.
PlanState = Literal["planned", "simulated", "applied"]


class ImportPlan(BaseModel):
    """The full diff against current project state."""

    model_config = ConfigDict(extra="forbid")

    entities: list[PlannedEntity] = Field(default_factory=list)
    counts: PlanCounts = Field(default_factory=PlanCounts)
    state: PlanState = "planned"


# ---------------------------------------------------------------------------
# Final report
# ---------------------------------------------------------------------------


ImportStatus = Literal[
    "success",
    "partial_success",
    "failed",
    "validation_failed",
]


class SettingSuggestion(BaseModel):
    """A project setting a source suggests (spec D22, D28)."""

    model_config = ConfigDict(extra="forbid")

    # The suggested value of the runtime config field
    value: Any
    # For a setting inferred from the source's models: how many follow the
    # value, out of how many. None for a value copied from the source (e.g.
    # its dbt_project.yml)
    matching: int | None = None
    total: int | None = None
    # The project's value it was compared with (its runtime config's, or the
    # default that applies when the project sets none)
    current: Any = None
    # The source file a copied value comes from (``dbt_project.yml``, ``package
    # files``); None for a value inferred from the models
    source: str | None = None


class ProjectSettings(BaseModel):
    """Project settings a source suggests (a dbt project import, D22/D25/D28).

    Keyed by runtime config field (``EngineRuntimeConfig``): naming patterns
    (``stage_naming``), layer schemas and materializations, defaults
    (``default_load_date_value``, ``include_source_columns``, ...),
    ``add_default_tags``, ``use_delivery_method``, and copies of the dbt
    project's files (``dbt_project_name``, ``profile_name``, ``global_vars``,
    ``dbt_project_models``, ``dbt_project_settings``, ``dbt_packages``). A
    dotted key sets one entry of a mapping field (``folders.raw_vault``,
    ``model_materializations.pit``). Only values that differ from the
    project's are suggested. The import doesn't apply them: the caller does
    (the CLI asks and writes config.yml, Studio offers them).

    ``found`` holds every setting the source tells, the ones the project
    already follows too, so a caller can show the whole picture: what each
    convention is, how many models follow it, and whether the project's
    setting already matches (the key isn't in ``suggestions``).
    """

    model_config = ConfigDict(extra="forbid")

    # What differs from the project's settings: what applying would change
    suggestions: dict[str, SettingSuggestion] = Field(default_factory=dict)
    # Everything the source tells, whether it differs or not
    found: dict[str, SettingSuggestion] = Field(default_factory=dict)

    def is_empty(self) -> bool:
        return not self.suggestions


class ImportReport(BaseModel):
    """The single artifact returned by `import_metadata()`."""

    model_config = ConfigDict(extra="forbid")

    import_run_id: UUID
    project_id: UUID
    status: ImportStatus
    is_dry_run: bool
    started_at: datetime
    finished_at: datetime
    timings_ms: dict[str, int] = Field(default_factory=dict)
    options: ImportOptions
    source_type: str
    source_name: str
    plan: ImportPlan
    issues: list[Issue] = Field(default_factory=list)
    # Settings the source suggests for the project (dbt project imports)
    project_settings: ProjectSettings | None = None

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0

    def worst_issue(self) -> Issue | None:
        """Return the first error, then the first warning, or None."""
        for severity in ("error", "warning", "info"):
            for issue in self.issues:
                if issue.severity == severity:
                    return issue
        return None


# ---------------------------------------------------------------------------
# Progress events
# ---------------------------------------------------------------------------


ProgressStatus = Literal["started", "in_progress", "done", "failed"]


class ProgressEvent(BaseModel):
    """Lifecycle event emitted as the pipeline runs.

    Every stage emits `started` and `done`. The execute stage also emits one
    `in_progress` event per entity it applies, with `current` (1-based) and
    `total`. `message` is a short, plain sentence; `detail` holds small
    JSON-serializable values (str, int, float, bool, None, and lists and
    dicts of those) for logs and progress bars.

    `detail` by stage and status:

    - `parse` / `done`: ``{"read": {<kind>: count}}``, what the source holds
      as the parser models it. Excel and SQLite sources are read as sheets
      of rows: the keys are the sheet names (``source_data``,
      ``standard_hub``, ...), the counts their rows; the sheets become
      entities in the validate stage. The other sources are read as
      entities: ``source_system``, ``source_table``, ``source_column``,
      ``hub``, ``link``, ``satellite``, ``pit``, ``reference_table``,
      ``snapshot_control`` and ``prejoin``, every key present.
    - `validate` / `done`: ``{"errors": n, "warnings": n}``, the issues the
      validate stage found.
    - `plan` / `done`: ``{"totals": {...}, "by_entity_type": {...}}``, the
      planned actions as `PlanCounts` has them.
    - `execute` / `in_progress`: one per planned entity the executor applies
      (deletes first, then the rest in plan order; planned skips aren't
      applied), ``{"entity_type", "name", "action"}``. ``action`` is what
      applying it did, as the report's plan names it: ``create``,
      ``update``, ``unchanged``, ``delete``, or ``skip`` if writing it
      failed. A dry run reports the same, and says "Would create ...".
    - `execute` / `done`: ``{"applied": n}``, the entities the import
      created, updated or deleted (0 for a dry run or a rolled-back run).

    Other events have no `detail`. A caller can drive a progress bar from
    these events; Studio's Celery task updates `Job.current_step` mid-import
    and keeps a run's detailed log.
    """

    model_config = ConfigDict(extra="forbid")

    stage: PipelineStage
    status: ProgressStatus
    message: str
    current: int | None = None
    total: int | None = None
    detail: dict[str, Any] | None = None
