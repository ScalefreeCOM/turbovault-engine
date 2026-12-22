"""
Stage 2 — Validate.

Wraps the legacy `validate_export()` and re-types every
`ValidationError` / `ValidationWarning` as a structured `Issue` with
`stage="validate"`, a dot-separated stable code, and an `EntityRef`
populated with the entity's group so downstream selection filtering
works.

If `options.entity_selection` is set, the stage post-filters issues so
only those targeting selected entities reach the report. (Transitive
dependents — e.g. issues on satellites of a selected hub — are not yet
included; that is tracked as a future polish.)
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from engine.services.export.builder import WholeProjectNames
from engine.services.export.models import ProjectExport
from engine.services.generation.errors import make_issue
from engine.services.generation.types import (
    EntityRef,
    GenerationOptions,
    Issue,
    IssueLocation,
)
from engine.services.generation.validators import (
    ValidationError,
    ValidationResult,
    ValidationWarning,
    validate_export,
)

# Map the legacy numeric code emitted by `validators.py` to a dot-separated
# stable code in the new taxonomy. Codes the legacy validator does not emit
# fall through with their original alphanumeric form.
_LEGACY_CODE_MAP: dict[str, str] = {
    "SRC_001": "validate.source.no_schema",
    "SRC_002": "validate.source.no_tables",
    "SRC_003": "validate.source.sources_file_invalid",
    "STG_001": "validate.stage.no_source_table",
    "STG_002": "validate.stage.no_keys",
    "STG_003": "validate.stage.derived_column_no_datatype",
    "STG_004": "validate.stage.uses_load_column",
    "STG_005": "validate.stage.duplicate_hashdiff",
    "STG_006": "validate.stage.duplicate_hashkey",
    "REF_001": "validate.reference_table.satellite_without_v1",
    "HUB_001": "validate.hub.missing_hashkey",
    "HUB_002": "validate.hub.no_business_keys",
    "HUB_003": "validate.hub.no_source_tables",
    "LNK_001": "validate.link.missing_hashkey",
    "LNK_002": "validate.link.too_few_hubs",
    "LNK_003": "validate.link.no_sources",
    "LNK_004": "validate.link.nh_without_payload",
    "LNK_005": "validate.link.no_hashkey_input",
    "SAT_001": "validate.satellite.no_parent",
    "SAT_002": "validate.satellite.no_stage",
    "SAT_003": "validate.satellite.no_columns",
    "SAT_004": "validate.satellite.no_hashdiff",
    "SAT_005": "validate.satellite.payload_reserved_word",
    "PIT_001": "validate.pit.no_satellites",
    "PIT_002": "validate.pit.no_snapshot_logic",
    "PIT_003": "validate.pit.no_tracked_entity",
    "SNAP_001": "validate.snapshot.no_name",
    "SNAP_002": "validate.snapshot.no_start_date",
    "SNAP_003": "validate.snapshot.no_logic_patterns",
    "MDL_001": "validate.model.duplicate_name",
    "MDL_002": "validate.model.invalid_name",
    "MDL_003": "validate.model.invalid_folder",
    "NAM_001": "validate.name.invalid",
    "NAM_002": "validate.name.case_collision",
    "NAM_003": "validate.name.source_needs_quoting",
    "NAM_004": "validate.name.reserved_word",
    "NAM_005": "validate.name.too_long",
    "NAM_006": "validate.name.invalid_source_name",
    "NAM_007": "validate.name.unusual_display_name",
    "NAM_008": "validate.name.technical_name_collision",
    "NAM_009": "validate.name.invalid_display_name",
    "NAM_010": "validate.name.non_ascii",
}


# The datavault4dbt variable that keeps the columns rsrc/ldts are read from.
_COPY_LOAD_COLUMNS_VAR = "datavault4dbt.copy_rsrc_ldts_input_columns"


def validate(
    *,
    project_export: ProjectExport,
    options: GenerationOptions,
    global_vars: Mapping[str, Any] | None = None,
    whole_project: WholeProjectNames | None = None,
) -> list[Issue]:
    """Run validation against the export and return structured issues.

    Returns an empty list when `options.skip_validation` is True (the
    caller asked to bypass validation entirely). `global_vars` are the
    datavault4dbt variables the project is generated with. `whole_project`:
    the whole project's names, when the export is a scoped build's.
    """
    if options.skip_validation:
        return []

    # Off-type vars are reported when the project file is rendered, not here.
    keeps = (
        global_vars.get(_COPY_LOAD_COLUMNS_VAR)
        if isinstance(global_vars, Mapping)
        else None
    )
    result: ValidationResult = validate_export(
        project_export,
        keeps_load_columns=keeps is True or str(keeps).lower() == "true",
        generate_satellite_v1_views=options.generate_satellite_v1_views,
        whole_project=whole_project,
    )
    group_lookup = _build_group_lookup(project_export)

    issues: list[Issue] = []
    for err in result.errors:
        issues.append(_to_issue(err, severity="error", group_lookup=group_lookup))
    for warn in result.warnings:
        issues.append(_to_issue(warn, severity="warning", group_lookup=group_lookup))
    for info in result.infos:
        issues.append(_to_issue(info, severity="info", group_lookup=group_lookup))

    selection = options.entity_selection
    if selection is None or selection.is_unrestricted():
        return issues
    return [i for i in issues if i.entity is None or selection.matches(i.entity)]


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _to_issue(
    raw: ValidationError | ValidationWarning,
    *,
    severity,
    group_lookup: dict[tuple[str, str], str | None],
) -> Issue:
    code = _LEGACY_CODE_MAP.get(raw.code, raw.code or "validate.unknown")
    group = group_lookup.get((raw.entity_type, raw.entity_name))
    return make_issue(
        severity=severity,
        code=code,
        stage="validate",
        message=raw.message,
        location=IssueLocation(
            entity_type=raw.entity_type or None,
            entity_name=raw.entity_name or None,
            field=raw.field or None,
        ),
        entity=(
            EntityRef(
                type=raw.entity_type,
                name=raw.entity_name,
                group=group,
            )
            if raw.entity_type and raw.entity_name
            else None
        ),
    )


def _build_group_lookup(
    project_export: ProjectExport,
) -> dict[tuple[str, str], str | None]:
    """Index every entity by (type, name) → group so issues can carry it.

    Group filtering at the validate stage depends on this — if the lookup
    doesn't have an entry, the entity has no group and falls into the
    'no group' bucket for selection purposes.
    """
    lookup: dict[tuple[str, str], str | None] = {}
    for hub in project_export.hubs:
        lookup[("hub", hub.hub_name)] = hub.group
    for link in project_export.links:
        lookup[("link", link.link_name)] = link.group
    for sat in project_export.satellites:
        lookup[("satellite", sat.satellite_name)] = sat.group
    for pit in project_export.pits:
        lookup[("pit", pit.pit_name)] = pit.group
    for rt in project_export.reference_tables:
        lookup[("reference_table", rt.table_name)] = rt.group
    # Sources, stages, and snapshot controls don't have groups in the
    # current export schema — leave them out of the lookup so they fall
    # through to None.
    return lookup
