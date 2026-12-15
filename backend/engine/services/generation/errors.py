"""
Internal exception hierarchy and helpers for building Issues.

Pipeline stages never let these escape to callers — the runner catches
them at stage boundaries and translates them into `Issue`s on the report.
Code paths that must abort the entire run raise `PipelineAbort` with a
single Issue carrying everything the user needs to act.
"""

from __future__ import annotations

from engine.services.generation.types import (
    EntityRef,
    Issue,
    IssueLocation,
    PipelineStage,
    Severity,
)


def make_issue(
    *,
    severity: Severity,
    code: str,
    message: str,
    stage: PipelineStage,
    location: IssueLocation | None = None,
    entity: EntityRef | None = None,
    suggestion: str | None = None,
) -> Issue:
    """Construct an Issue with all the boilerplate kwargs in one place."""
    return Issue(
        severity=severity,
        code=code,
        message=message,
        stage=stage,
        location=location,
        entity=entity,
        suggestion=suggestion,
    )


class PipelineAbort(Exception):
    """Raised inside a stage when the run cannot continue.

    Carries a single Issue so the runner can record it and finalize the
    report cleanly. Used for fail-fast errors and unrecoverable conditions
    at any stage (e.g. project export build failure, missing dbt output
    path).
    """

    def __init__(self, issue: Issue):
        self.issue = issue
        super().__init__(issue.message)


# ---------------------------------------------------------------------------
# Issue codes (centralized — keep in sync with codes.md for users)
# ---------------------------------------------------------------------------


class Code:
    # Build stage
    BUILD_PROJECT_LOAD_FAILED = "build.project_load_failed"
    BUILD_EXPORT_INCONSISTENT = "build.export_inconsistent"

    # Validate stage — sources / stages
    VALIDATE_SOURCE_NO_SCHEMA = "validate.source.no_schema"
    VALIDATE_SOURCE_NO_TABLES = "validate.source.no_tables"
    VALIDATE_STAGE_NO_SOURCE_TABLE = "validate.stage.no_source_table"
    VALIDATE_STAGE_NO_KEYS = "validate.stage.no_keys"
    VALIDATE_STAGE_DUPLICATE_HASHDIFF = "validate.stage.duplicate_hashdiff"
    VALIDATE_STAGE_NOT_GENERATED = "validate.stage.not_generated"
    VALIDATE_REFERENCE_TABLE_SATELLITE_WITHOUT_V1 = (
        "validate.reference_table.satellite_without_v1"
    )

    # Validate stage — model names and folders
    VALIDATE_MODEL_DUPLICATE_NAME = "validate.model.duplicate_name"
    VALIDATE_MODEL_INVALID_NAME = "validate.model.invalid_name"
    VALIDATE_MODEL_INVALID_FOLDER = "validate.model.invalid_folder"

    # Validate stage — hubs
    VALIDATE_HUB_MISSING_HASHKEY = "validate.hub.missing_hashkey"
    VALIDATE_HUB_NO_BUSINESS_KEYS = "validate.hub.no_business_keys"
    VALIDATE_HUB_NO_SOURCE_TABLES = "validate.hub.no_source_tables"

    # Validate stage — links
    VALIDATE_LINK_MISSING_HASHKEY = "validate.link.missing_hashkey"
    VALIDATE_LINK_TOO_FEW_HUBS = "validate.link.too_few_hubs"
    VALIDATE_LINK_NH_WITHOUT_PAYLOAD = "validate.link.nh_without_payload"
    VALIDATE_LINK_NO_HASHKEY_INPUT = "validate.link.no_hashkey_input"
    VALIDATE_LINK_NO_SOURCES = "validate.link.no_sources"

    # Validate stage — satellites
    VALIDATE_SATELLITE_NO_PARENT = "validate.satellite.no_parent"
    VALIDATE_SATELLITE_NO_STAGE = "validate.satellite.no_stage"
    VALIDATE_SATELLITE_NO_COLUMNS = "validate.satellite.no_columns"
    VALIDATE_SATELLITE_NO_HASHDIFF = "validate.satellite.no_hashdiff"

    # Validate stage — PITs
    VALIDATE_PIT_NO_SATELLITES = "validate.pit.no_satellites"
    VALIDATE_PIT_NO_SNAPSHOT_LOGIC = "validate.pit.no_snapshot_logic"
    VALIDATE_PIT_NO_TRACKED_ENTITY = "validate.pit.no_tracked_entity"

    # Validate stage — snapshot controls
    VALIDATE_SNAPSHOT_NO_NAME = "validate.snapshot.no_name"
    VALIDATE_SNAPSHOT_NO_START_DATE = "validate.snapshot.no_start_date"
    VALIDATE_SNAPSHOT_NO_LOGIC_PATTERNS = "validate.snapshot.no_logic_patterns"

    # Validate stage — names (#450)
    VALIDATE_NAME_INVALID = "validate.name.invalid"
    VALIDATE_NAME_CASE_COLLISION = "validate.name.case_collision"
    VALIDATE_NAME_SOURCE_NEEDS_QUOTING = "validate.name.source_needs_quoting"
    # Studio's naming rules (#451)
    VALIDATE_NAME_RESERVED_WORD = "validate.name.reserved_word"
    VALIDATE_NAME_TOO_LONG = "validate.name.too_long"
    VALIDATE_NAME_INVALID_SOURCE_NAME = "validate.name.invalid_source_name"
    VALIDATE_NAME_UNUSUAL_DISPLAY_NAME = "validate.name.unusual_display_name"
    VALIDATE_NAME_TECHNICAL_NAME_COLLISION = "validate.name.technical_name_collision"
    VALIDATE_NAME_INVALID_DISPLAY_NAME = "validate.name.invalid_display_name"
    VALIDATE_NAME_NON_ASCII = "validate.name.non_ascii"
    # best_effort: an entity left out because of a name error (its own or one
    # it depends on)
    VALIDATE_NAME_ENTITY_LEFT_OUT = "validate.name.entity_left_out"

    # Plan stage
    PLAN_UNSUPPORTED_OUTPUT_TYPE = "plan.unsupported_output_type"
    PLAN_EMPTY_PROJECT = "plan.empty_project"

    # Render stage
    RENDER_TEMPLATE_NOT_FOUND = "render.template_not_found"
    RENDER_TEMPLATE_OUTDATED = "render.template_outdated"
    RENDER_TEMPLATE_RENDER_FAILED = "render.template_render_failed"
    RENDER_ENTITY_SKIPPED = "render.entity_skipped"
    RENDER_INVALID_GLOBAL_VARS = "render.invalid_global_vars"
    RENDER_INVALID_PROFILES = "render.invalid_profiles"
    RENDER_LITERAL_SECRET_IN_PROFILE = "render.literal_secret_in_profile"
    RENDER_INVALID_MATERIALIZATION = "render.invalid_materialization"
    RENDER_PRESTAGE_MAINTAINED_IN_DBT = "render.prestage.maintained_in_dbt"
    RENDER_SNAPSHOT_V0_MAINTAINED_IN_DBT = (
        "render.snapshot_control.v0_maintained_in_dbt"
    )
    RENDER_PROJECT_FILES_KEPT = "render.project_files_kept"
    RENDER_PROJECT_NEEDS_PACKAGE = "render.project_needs_package"
    RENDER_PROJECT_NEEDS_VARS = "render.project_needs_vars"
    RENDER_PROJECT_MATERIALIZATION_DIFFERS = "render.project_materialization_differs"
    RENDER_UNSAFE_PATH = "render.unsafe_path"

    # Write stage
    WRITE_IO_ERROR = "write.io_error"
    WRITE_PATH_COLLISION = "write.path_collision"
    WRITE_PATH_OUTSIDE_OUTPUT = "write.path_outside_output"
    WRITE_ZIP_FAILED = "write.zip_failed"
    WRITE_STALE_FILE = "write.stale_file"
    WRITE_STALE_FILE_REMOVED = "write.stale_file_removed"
    WRITE_STALE_FILE_CHANGED = "write.stale_file_changed"
    WRITE_FILES_REPLACED = "write.files_replaced"
    WRITE_FILES_KEPT_UNCHANGED = "write.files_kept_unchanged"
    WRITE_SOURCES_KEPT = "write.sources_kept"
    WRITE_MODEL_DEFINED_TWICE = "write.model_defined_twice"
    WRITE_SOURCE_DEFINED_TWICE = "write.source_defined_twice"
    WRITE_RECORD_ENTRY_IGNORED = "write.record_entry_ignored"

    # SQLMesh render stage — unsupported entity types
    SQLMESH_UNSUPPORTED_REFERENCE_HUB = "render.sqlmesh.unsupported.reference_hub"
    SQLMESH_UNSUPPORTED_NON_HISTORIZED_LINK = (
        "render.sqlmesh.unsupported.non_historized_link"
    )
    SQLMESH_UNSUPPORTED_SATELLITE_TYPE = "render.sqlmesh.unsupported.satellite_type"
    SQLMESH_UNSUPPORTED_REFERENCE_TABLE = "render.sqlmesh.unsupported.reference_table"
    SQLMESH_UNSUPPORTED_PIT = "render.sqlmesh.unsupported.pit"
    SQLMESH_UNSUPPORTED_SNAPSHOT_CONTROL = "render.sqlmesh.unsupported.snapshot_control"
    SQLMESH_HUB_NO_SOURCES = "render.sqlmesh.hub_no_sources"
    SQLMESH_LINK_NO_SOURCES = "render.sqlmesh.link_no_sources"
    SQLMESH_DIALECT_NOT_SET = "render.sqlmesh.dialect_not_set"
    SQLMESH_HUB_KEY_RENAME_CONFLICT = "render.sqlmesh.hub_key_rename_conflict"
    SQLMESH_SATELLITE_PARENT_SKIPPED = "render.sqlmesh.satellite_parent_skipped"
    SQLMESH_LINK_HUB_SKIPPED = "render.sqlmesh.link_hub_skipped"
    SQLMESH_UNSUPPORTED_PREJOIN = "render.sqlmesh.unsupported.prejoin"
    SQLMESH_PREJOIN_DEPENDENT_SKIPPED = "render.sqlmesh.prejoin_dependent_skipped"
    SQLMESH_UNSUPPORTED_PRESTAGE = "render.sqlmesh.unsupported.prestage"
    SQLMESH_PRESTAGE_DEPENDENT_SKIPPED = "render.sqlmesh.prestage_dependent_skipped"
    SQLMESH_SETTINGS_IGNORED = "render.sqlmesh.settings_ignored"

    # Internal
    INTERNAL_BUG = "internal.bug"
