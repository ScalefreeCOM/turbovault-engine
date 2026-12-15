"""JSON parser: TurboVault project export → DomainModel.

JSON exports are already structured, so we skip the IR layer and produce
a DomainModel directly. The export schema is owned by
`engine.services.export.models.ProjectExport`.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, ValidationError

from engine.models.output_attributes import file_path_folder
from engine.services.export.models import ModelOutputAttributes, ProjectExport
from engine.services.imports.domain import (
    CLEAR,
    DPIT,
    DDerivedColumn,
    DHub,
    DHubColumn,
    DHubSourceMapping,
    DLink,
    DLinkColumn,
    DLinkHubReference,
    DLinkHubSourceMapping,
    DLinkSourceMapping,
    DModelOutput,
    DomainModel,
    DPrejoin,
    DPrejoinExtractionColumn,
    DReferenceTable,
    DRefSatAssignment,
    DSatellite,
    DSatelliteColumn,
    DSnapshotControl,
    DSnapshotControlLogic,
    DSourceColumn,
    DSourceSystem,
    DSourceTable,
)
from engine.services.imports.errors import Code, PipelineAbort, make_issue
from engine.services.imports.types import IssueLocation
from engine.services.source_values import written_value


def parse_json(path: Path) -> DomainModel:
    """Read a TurboVault JSON export and produce a DomainModel."""
    if not path.exists():
        raise PipelineAbort(
            make_issue(
                severity="error",
                code=Code.SOURCE_UNREADABLE,
                stage="parse",
                message=f"File not found: {path}",
                location=IssueLocation(file=str(path)),
            )
        )

    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PipelineAbort(
            make_issue(
                severity="error",
                code=Code.SOURCE_UNREADABLE,
                stage="parse",
                message=f"Could not read JSON file: {exc}",
                location=IssueLocation(file=str(path)),
            )
        ) from exc

    try:
        # Validate JSON parses first to distinguish "malformed" from "wrong shape".
        json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise PipelineAbort(
            make_issue(
                severity="error",
                code=Code.SOURCE_INVALID_JSON,
                stage="parse",
                message=f"The file is not valid JSON: {exc.msg} (line {exc.lineno}).",
                location=IssueLocation(file=str(path), row=exc.lineno),
                suggestion="Re-export the project as JSON from a working environment.",
            )
        ) from exc

    try:
        export = ProjectExport.model_validate_json(raw_text)
    except ValidationError as exc:
        # First validation issue is usually the most informative.
        first = exc.errors()[0] if exc.errors() else None
        msg = (
            f"JSON does not match TurboVault export schema: {first.get('msg')}"
            if first
            else "JSON does not match TurboVault export schema."
        )
        raise PipelineAbort(
            make_issue(
                severity="error",
                code=Code.SOURCE_INVALID_JSON,
                stage="parse",
                message=msg,
                location=IssueLocation(file=str(path)),
                suggestion="Re-export the project using a recent Engine version.",
            )
        ) from exc

    return _project_export_to_domain(export)


# ---------------------------------------------------------------------------
# Fields newer exports carry
# ---------------------------------------------------------------------------
#
# A field an export doesn't have (written before the field existed) reads as
# None: the project keeps its value. One it has is restored, an empty value
# included (CLEAR).


def _given(definition: BaseModel, field: str) -> Any:
    """The field's value, or None when the export doesn't have the field."""
    if field not in definition.model_fields_set:
        return None
    return getattr(definition, field)


def _optional(definition: BaseModel, field: str) -> Any:
    """Like ``_given``, with an empty value (None, "", []) read as CLEAR."""
    if field not in definition.model_fields_set:
        return None
    value = getattr(definition, field)
    if value is None or (isinstance(value, str | list) and not value):
        return CLEAR
    return value


def _text(definition: BaseModel, field: str) -> str | None:
    """A text field stored as "" when empty; None when the export doesn't
    have the field (exports from before it existed)."""
    if field not in definition.model_fields_set:
        return None
    return getattr(definition, field) or ""


def _mapping(definition: BaseModel, field: str) -> dict[str, Any] | None:
    """A mapping field; None when the export doesn't have the field."""
    if field not in definition.model_fields_set:
        return None
    return dict(getattr(definition, field) or {})


def _outputs(definition: BaseModel) -> dict[str, DModelOutput] | None:
    """The entity's stored model outputs (its ``generation_config``), or None
    for exports without them."""
    if "generation_config" not in definition.model_fields_set:
        return None
    return {
        kind: _output(kind, attributes)
        for kind, attributes in definition.generation_config.dbt.items()
    }


def _output(kind: str, attributes: ModelOutputAttributes) -> DModelOutput:
    """One output kind's attributes as stored values: a ``file_path`` gives
    the folder, and its file name the model's name (see ``DModelOutput``)."""
    folder = file_name = None
    if attributes.file_path:
        folder = file_path_folder(attributes.file_path)
        file_name = PurePosixPath(attributes.file_path).name.removesuffix(".sql")
    return DModelOutput(
        kind=kind,
        model_name=attributes.model_name,
        folder=folder,
        file_name=file_name,
        alias=attributes.alias,
        schema_name=attributes.schema_name,
        database_name=attributes.database,
        materialized=attributes.materialized,
        tags=list(attributes.tags) if attributes.tags is not None else None,
        config=(
            dict(attributes.custom_config_json)
            if attributes.custom_config_json
            else None
        ),
        generate_yaml=attributes.generate_yaml,
    )


def _effectivity_options(entity: Any, definition: BaseModel) -> None:
    """Copy an export's effectivity satellite options onto a hub or link."""
    if "effectivity_options" not in definition.model_fields_set:
        return
    options = definition.effectivity_options
    entity.effectivity_is_active_alias = options.is_active_alias or CLEAR
    entity.effectivity_disable_hwm = options.disable_hwm
    entity.effectivity_additional_columns = list(options.additional_columns) or CLEAR


def _snapshot_controls_by_model(export: ProjectExport) -> dict[str, str]:
    """Snapshot control names by the names of their models.

    PITs and reference tables name the control's logic model (v1), which a
    stored model name may have renamed.
    """
    names: dict[str, str] = {}
    for ctrl in export.snapshot_controls:
        for output in (ctrl.v0_output, ctrl.v1_output):
            if output is not None:
                names.setdefault(output.model_name, ctrl.name)
    return names


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------


def _project_export_to_domain(export: ProjectExport) -> DomainModel:
    model = DomainModel()

    # Groups
    for hub in export.hubs:
        if hub.group:
            model.groups.add(hub.group)
    for link in export.links:
        if link.group:
            model.groups.add(link.group)
    for sat in export.satellites:
        if sat.group:
            model.groups.add(sat.group)
    for rt in export.reference_tables:
        if rt.group:
            model.groups.add(rt.group)
    for pit in export.pits:
        if pit.group:
            model.groups.add(pit.group)

    # Sources
    # In JSON we identify tables by their physical name (since there is no
    # external identifier). We synthesize identifiers as "{system}|{table}".
    for sys_def in export.sources:
        system = DSourceSystem(
            name=sys_def.name,
            schema_name=sys_def.schema_name,
            database_name=sys_def.database_name,
            description=sys_def.description,
            record_source_value=written_value(sys_def.record_source),
            static_part_of_record_source=written_value(
                sys_def.static_part_of_record_source
            ),
            load_date_value=written_value(sys_def.load_date),
            include_source_columns=_optional(sys_def, "include_source_columns"),
            enable_ghost_records=_optional(sys_def, "enable_ghost_records"),
            delivery_method=_optional(sys_def, "delivery_method"),
            dbt_source_name=_text(sys_def, "dbt_source_name"),
            sources_file=_text(sys_def, "sources_file"),
            dbt_properties=_mapping(sys_def, "dbt_properties"),
        )
        for table_def in sys_def.tables:
            identifier = f"{sys_def.name}|{table_def.table_name}"
            table = DSourceTable(
                identifier=identifier,
                physical_name=table_def.table_name,
                alias=written_value(table_def.alias),
                record_source_value=written_value(table_def.record_source),
                static_part_of_record_source=written_value(
                    table_def.static_part_of_record_source
                ),
                load_date_value=written_value(table_def.load_date),
                description=table_def.description,
                include_source_columns=_optional(table_def, "include_source_columns"),
                enable_ghost_records=_optional(table_def, "enable_ghost_records"),
                sequence_column=_optional(table_def, "sequence_column"),
                delivery_method=_optional(table_def, "delivery_method"),
                warehouse_identifier=_text(table_def, "identifier"),
                dbt_properties=_mapping(table_def, "dbt_properties"),
                data_tests=(
                    list(table_def.data_tests)
                    if "data_tests" in table_def.model_fields_set
                    else None
                ),
                outputs=_outputs(table_def),
            )
            # Exports from before these existed don't carry them; the table
            # then keeps what it has.
            given = table_def.model_fields_set
            if "multi_active_key" in given:
                table.multi_active_key = list(table_def.multi_active_key)
            if "multi_active_main_hashkey" in given:
                table.multi_active_main_hashkey = (
                    table_def.multi_active_main_hashkey or ""
                )
            if "kept_hashed_columns" in given:
                table.kept_hashed_columns = dict(table_def.kept_hashed_columns)
            # Exports from before pre-stages existed don't carry it; the table
            # then keeps its type.
            if "table_type" in table_def.model_fields_set:
                table.table_type = table_def.table_type
                model.describes_prestages = True
            # Exports from before stage-less tables and lineage existed don't
            # carry them; the table then keeps what it has.
            if "generate_stage" in table_def.model_fields_set:
                table.generate_stage = table_def.generate_stage
            if "reads" in table_def.model_fields_set:
                table.reads = [
                    f"{read.source_system}|{read.table_name}"
                    for read in table_def.reads
                ]
            for col in table_def.columns:
                table.columns[col.column_name.lower()] = DSourceColumn(
                    name=col.column_name,
                    datatype=col.datatype or "",
                    description=col.description,
                    is_missing=_given(col, "is_missing"),
                    data_tests=(
                        list(col.data_tests)
                        if "data_tests" in col.model_fields_set
                        else None
                    ),
                )
            # Exports from before derived columns existed don't list them;
            # leave the table's derived columns alone for those.
            if "derived_columns" in table_def.model_fields_set:
                table.derived_columns = {
                    derived.column_name.lower(): DDerivedColumn(
                        name=derived.column_name,
                        expression=derived.expression,
                        datatype=derived.datatype,
                        description=derived.description,
                    )
                    for derived in table_def.derived_columns
                }
            system.tables[identifier] = table
            # Also expose by raw physical name for lookups from hubs/links/sats.
            system.tables.setdefault(table_def.table_name, table)
        model.source_systems[sys_def.name] = system

    # Hubs
    for hub_def in export.hubs:
        hub = DHub(
            physical_name=hub_def.hub_name,
            hub_type="reference" if hub_def.hub_type == "reference" else "standard",
            hashkey_name=hub_def.hashkey.hashkey_name if hub_def.hashkey else None,
            create_record_tracking_satellite=hub_def.create_record_tracking_satellite,
            create_effectivity_satellite=hub_def.create_effectivity_satellite,
            group_name=hub_def.group,
            description=hub_def.description,
            disable_hwm=_given(hub_def, "disable_hwm"),
            outputs=_outputs(hub_def),
        )
        _effectivity_options(hub, hub_def)
        for i, col_name in enumerate(hub_def.business_key_columns):
            hub.columns.append(
                DHubColumn(name=col_name, column_type="business_key", sort_order=i + 1)
            )
        for i, col_name in enumerate(hub_def.reference_key_columns):
            hub.columns.append(
                DHubColumn(name=col_name, column_type="reference_key", sort_order=i + 1)
            )
        for i, col_name in enumerate(hub_def.additional_columns):
            hub.columns.append(
                DHubColumn(
                    name=col_name, column_type="additional_column", sort_order=i + 1
                )
            )

        # Only a column's own description: an inherited one stays inherited.
        for col in hub.columns:
            docs = hub_def.column_descriptions.get(col.name)
            if docs is not None and docs.description:
                col.description = docs.description

        # Source mappings — JSON exports include explicit hub_column → source_column maps.
        col_by_name = {c.name: c for c in hub.columns}
        for src_info in hub_def.source_tables:
            table_id = f"{src_info.source_system}|{src_info.source_table}"
            for col_mapping in src_info.column_mappings:
                col = col_by_name.get(col_mapping.hub_column)
                if col is None:
                    continue
                # The transformation belongs to the hub column, but the export
                # repeats it on every source mapping of that column. Take the
                # first one that carries a value.
                if (
                    col.target_column_transformation is None
                    and col_mapping.target_column_transformation
                ):
                    col.target_column_transformation = (
                        col_mapping.target_column_transformation
                    )
                if (
                    col.target_column_datatype is None
                    and col_mapping.target_column_datatype
                ):
                    col.target_column_datatype = col_mapping.target_column_datatype
                col.source_mappings.append(
                    DHubSourceMapping(
                        source_table_identifier=table_id,
                        source_column_name=col_mapping.source_column,
                        is_primary_source=src_info.is_primary_source,
                        # The stage hash key of a role-playing source
                        stage_hashkey_name=_optional(src_info, "hk_column"),
                    )
                )
        model.hubs[hub_def.hub_name] = hub

    # Links
    for link_def in export.links:
        link = DLink(
            physical_name=link_def.link_name,
            link_type=(
                "non_historized"
                if link_def.link_type == "non_historized"
                else "standard"
            ),
            hashkey_name=link_def.hashkey.hashkey_name,
            create_record_tracking_satellite=link_def.create_record_tracking_satellite,
            group_name=link_def.group,
            description=link_def.description,
            create_effectivity_satellite=_given(
                link_def, "create_effectivity_satellite"
            ),
            disable_hwm=_given(link_def, "disable_hwm"),
            union_strategy=_optional(link_def, "union_strategy"),
            outputs=_outputs(link_def),
        )
        _effectivity_options(link, link_def)
        for i, ref in enumerate(link_def.hub_references):
            link.hub_references.append(
                DLinkHubReference(
                    hub_physical_name=ref.hub_name,
                    hub_hashkey_alias_in_link=ref.hub_hashkey_alias_in_link or "",
                    sort_order=i + 1,
                )
            )
        for i, col_name in enumerate(link_def.payload_columns):
            link.columns.append(
                DLinkColumn(name=col_name, column_type="payload", sort_order=i + 1)
            )
        for i, col_name in enumerate(link_def.additional_columns):
            link.columns.append(
                DLinkColumn(
                    name=col_name, column_type="additional_column", sort_order=i + 1
                )
            )

        # Foreign hashkey (alias, else hub hashkey name) per hub reference. This
        # uniquely identifies a reference even when a link points at the same hub
        # more than once, so business-key source columns land on the right one.
        ref_foreign_hashkeys: list[str | None] = []
        for ref in link.hub_references:
            hub = model.hubs.get(ref.hub_physical_name)
            ref_foreign_hashkeys.append(
                ref.hub_hashkey_alias_in_link or (hub.hashkey_name if hub else None)
            )

        col_by_name = {c.name: c for c in link.columns}
        for src_info in link_def.source_tables:
            table_id = f"{src_info.source_system}|{src_info.source_table}"
            for col_mapping in src_info.columns:
                # A mapping may name a column brought in by a prejoin rather
                # than a column of the source table itself. Resolve the prejoin
                # target the same way stage prejoins are resolved, falling back
                # to the mapping's own source system. Absent in older exports,
                # in which case every mapping stays a direct source column.
                prejoin_target_id: str | None = None
                prejoin_target_table = getattr(
                    col_mapping, "source_prejoin_target_table", None
                )
                if prejoin_target_table:
                    prejoin_target_system = (
                        getattr(
                            col_mapping, "source_prejoin_target_source_system", None
                        )
                        or src_info.source_system
                    )
                    prejoin_target_id = (
                        f"{prejoin_target_system}|{prejoin_target_table}"
                    )

                if col_mapping.link_column_type == "business_key":
                    # Prefer the exact reference identified by the foreign hashkey;
                    # fall back to first hub owning a matching column for exports
                    # written before target_foreign_hashkey existed.
                    ref_idx = None
                    target_fhk = getattr(col_mapping, "target_foreign_hashkey", None)
                    if target_fhk is not None:
                        for i, fhk in enumerate(ref_foreign_hashkeys):
                            if fhk == target_fhk:
                                ref_idx = i
                                break
                    if ref_idx is None:
                        for i, ref in enumerate(link.hub_references):
                            hub = model.hubs.get(ref.hub_physical_name)
                            if hub is None:
                                continue
                            if any(
                                c.name == col_mapping.link_column_name
                                for c in hub.columns
                            ):
                                ref_idx = i
                                break
                    if ref_idx is not None:
                        # A business key's transformation lives on the hub
                        # column. Recover it here for hubs that are only ever
                        # loaded through this link (no direct hub source table,
                        # so the hub's own column_mappings never carried it).
                        if col_mapping.target_column_transformation:
                            ref_hub = model.hubs.get(
                                link.hub_references[ref_idx].hub_physical_name
                            )
                            if ref_hub is not None:
                                for hub_col in ref_hub.columns:
                                    if (
                                        hub_col.name == col_mapping.link_column_name
                                        and hub_col.target_column_transformation is None
                                    ):
                                        hub_col.target_column_transformation = (
                                            col_mapping.target_column_transformation
                                        )
                                        hub_col.target_column_datatype = (
                                            hub_col.target_column_datatype
                                            or col_mapping.target_column_datatype
                                        )
                        link.hub_source_mappings.append(
                            DLinkHubSourceMapping(
                                link_hub_ref_index=ref_idx,
                                hub_column_name=col_mapping.link_column_name,
                                source_table_identifier=table_id,
                                source_column_name=col_mapping.source_column_name,
                                prejoin_target_table_identifier=prejoin_target_id,
                            )
                        )
                else:
                    col = col_by_name.get(col_mapping.link_column_name)
                    if col is None:
                        # Non-business-key columns (payload, additional_column,
                        # dependent_child_key) may exist ONLY in the source-table
                        # mappings: the export lists payload/additional columns in
                        # their own arrays but dependent_child_key columns are
                        # carried solely here. Create the column on first sight so
                        # its source mapping isn't dropped.
                        col_type = col_mapping.link_column_type
                        if col_type not in (
                            "payload",
                            "additional_column",
                            "dependent_child_key",
                        ):
                            col_type = "payload"
                        col = DLinkColumn(
                            name=col_mapping.link_column_name,
                            column_type=col_type,
                            sort_order=len(link.columns) + 1,
                        )
                        link.columns.append(col)
                        col_by_name[col.name] = col
                    if (
                        col.target_column_transformation is None
                        and col_mapping.target_column_transformation
                    ):
                        col.target_column_transformation = (
                            col_mapping.target_column_transformation
                        )
                    if (
                        col.target_column_datatype is None
                        and col_mapping.target_column_datatype
                    ):
                        col.target_column_datatype = col_mapping.target_column_datatype
                    col.source_mappings.append(
                        DLinkSourceMapping(
                            source_table_identifier=table_id,
                            source_column_name=col_mapping.source_column_name,
                            prejoin_target_table_identifier=prejoin_target_id,
                        )
                    )
        for col in link.columns:
            docs = link_def.column_descriptions.get(col.name)
            if docs is not None and docs.description:
                col.description = docs.description
        model.links[link_def.link_name] = link

    # Satellites
    for sat_def in export.satellites:
        sat = DSatellite(
            physical_name=sat_def.satellite_name,
            satellite_type=sat_def.satellite_type or "standard",
            parent_entity_name=sat_def.parent_entity,
            parent_entity_type="hub" if sat_def.parent_entity_type == "hub" else "link",
            source_table_identifier=f"{sat_def.source_system}|{sat_def.source_table}",
            group_name=sat_def.group,
            description=sat_def.description,
            # The resolved name: the import stores it only where it differs
            # from the project's naming pattern.
            hashdiff_name=sat_def.hashdiff_name or None,
            hashdiff_alias=_optional(sat_def, "hashdiff_alias"),
            create_v1_view=_optional(sat_def, "create_v1_view"),
            v1_ledts_alias=_optional(sat_def, "v1_ledts_alias"),
            v1_add_is_current_flag=_given(sat_def, "v1_add_is_current_flag"),
            v1_include_payload=_given(sat_def, "v1_include_payload"),
            disable_hwm=_given(sat_def, "disable_hwm"),
            outputs=_outputs(sat_def),
        )
        for i, col_def in enumerate(sat_def.columns):
            sat.columns.append(
                DSatelliteColumn(
                    source_column_name=col_def.source_column,
                    target_column_name=col_def.target_column_name,
                    target_column_transformation=col_def.target_column_transformation,
                    target_column_datatype=col_def.target_column_datatype,
                    description=col_def.description,
                    is_multi_active_key=col_def.is_multi_active_key,
                    include_in_delta_detection=col_def.include_in_delta_detection,
                    sort_order=i + 1,
                    hashdiff_sort_order=_optional(col_def, "hashdiff_sort_order"),
                    payload_quoting=_text(col_def, "payload_quoting"),
                )
            )
        model.satellites[sat_def.satellite_name] = sat

    # Snapshot controls
    for ctrl in export.snapshot_controls:
        sc = DSnapshotControl(
            name=ctrl.name,
            start_date=ctrl.start_date,
            # No end date: snapshots run up to the current date
            end_date=ctrl.end_date or CLEAR,
            daily_time=ctrl.daily_time,
            sdts_alias=_optional(ctrl, "sdts_alias"),
            outputs=_outputs(ctrl),
            v0_maintained_in_dbt=_given(ctrl, "v0_maintained_in_dbt"),
        )
        for pattern in ctrl.logic_patterns:
            sc.logic_rules.append(
                DSnapshotControlLogic(
                    column_name=pattern.column_name,
                    component=pattern.component,
                    duration=pattern.duration,
                    unit=pattern.unit,
                    forever=pattern.forever,
                )
            )
        model.snapshot_controls[ctrl.name] = sc

    # Reference tables and PITs name their snapshot control's logic model
    controls_by_model = _snapshot_controls_by_model(export)

    # Reference tables
    for rt_def in export.reference_tables:
        model.reference_tables[rt_def.table_name] = DReferenceTable(
            physical_name=rt_def.table_name,
            reference_hub_name=rt_def.reference_hub_name,
            historization_type=rt_def.historization_type or "latest",
            snapshot_control_name=(
                controls_by_model.get(rt_def.snapshot_control_table or "")
                or rt_def.snapshot_control_table
            ),
            snapshot_logic_column=rt_def.snapshot_logic_column,
            group_name=rt_def.group,
            description=rt_def.description,
            outputs=_outputs(rt_def),
            satellite_assignments=[
                DRefSatAssignment(
                    satellite_name=s.satellite_name,
                    include_columns=list(s.include_columns),
                    exclude_columns=list(s.exclude_columns),
                )
                for s in rt_def.satellites
            ],
        )

    # PITs
    for pit_def in export.pits:
        # The export names the control's logic model. Older exports without
        # the control's models: its name with the suffix replaced.
        snapshot_v0 = controls_by_model.get(pit_def.snapshot_control_name) or (
            pit_def.snapshot_control_name.removesuffix("_v1").removesuffix("_v0")
            + "_v0"
        )
        model.pits[pit_def.pit_name] = DPIT(
            physical_name=pit_def.pit_name,
            tracked_entity_name=pit_def.tracked_entity_name,
            tracked_entity_type=(
                "hub" if pit_def.tracked_entity_type == "hub" else "link"
            ),
            satellite_names=list(pit_def.satellites),
            snapshot_control_name=snapshot_v0,
            snapshot_logic_column=pit_def.snapshot_logic_column,
            dimension_key_column_name=pit_def.dimension_key_column,
            pit_type=pit_def.pit_type,
            custom_record_source=pit_def.custom_record_source,
            group_name=pit_def.group,
            use_snapshot_optimization=_optional(pit_def, "use_snapshot_optimization"),
            include_business_objects_before_appearance=_given(
                pit_def, "include_business_objects_before_appearance"
            ),
            reads_satellite_v1=_given(pit_def, "reads_satellite_v1"),
            outputs=_outputs(pit_def),
        )

    # Prejoins are embedded in stage definitions in JSON exports.
    for stage in export.stages:
        if not stage.prejoins:
            continue
        source_table_id = f"{stage.source_system}|{stage.source_table}"
        for pj in stage.prejoins:
            # Prejoin targets may live in a different source system than the
            # stage. Older exports omit target_source_system; fall back to the
            # stage's own system so they keep resolving as before.
            target_system = pj.target_source_system or stage.source_system
            target_id = f"{target_system}|{pj.target_table}"
            prejoin = DPrejoin(
                source_table_identifier=source_table_id,
                target_table_identifier=target_id,
                operator=(
                    pj.join_conditions.operator.upper() if pj.join_conditions else "AND"
                ),
                source_join_columns=list(pj.join_conditions.source_columns or []),
                target_join_columns=list(pj.join_conditions.target_columns or []),
            )
            for ext in pj.extraction_columns:
                prejoin.extraction_columns.append(
                    DPrejoinExtractionColumn(
                        source_column_name=ext.source_column_name,
                        alias=ext.target_column_alias,
                    )
                )
            model.prejoins.append(prejoin)

    return model
