"""
Stage 4 — Render.

Produces `GeneratedArtifact` objects in memory for each output type.
None of these artifacts have a `path` yet; the write stage decides what
to do with them (write to disk for a real run, discard for a dry-run).

For dbt: invokes the existing `DbtProjectGenerator` against a temporary
working directory, reads every emitted file back into memory, then
discards the temp tree. This keeps the dbt renderer un-refactored while
still giving us in-memory artifacts to ship through the report.

For json/dbml: calls the existing exporters and wraps their string
output in a single artifact.

Errors during render (template not found, render failure on one entity,
etc.) become `render.*` Issues. In `best_effort` mode the entity is
skipped and the pipeline continues; in `fail_fast` the runner aborts.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from engine.services.export.exporters.dbml_exporter import DBMLExporter
from engine.services.export.exporters.json_exporter import JSONExporter
from engine.services.export.models import ProjectExport
from engine.services.generation import project_yml
from engine.services.generation.dbt_target import DbtTarget
from engine.services.generation.errors import Code, make_issue
from engine.services.generation.folder_config import FolderConfig, GenerationConfig
from engine.services.generation.generator import DbtProjectGenerator
from engine.services.generation.progress import ProgressCallback, emit
from engine.services.generation.renderers.sqlmesh_renderer import render_sqlmesh
from engine.services.generation.template_resolver import TemplateResolver
from engine.services.generation.types import (
    ArtifactKind,
    EntityRef,
    GeneratedArtifact,
    GenerationOptions,
    Issue,
    OutputType,
)
from engine.services.naming import dbt_project_name
from engine.services.runtime_config import EngineRuntimeConfig

logger = logging.getLogger(__name__)


def render(
    *,
    project_export: ProjectExport,
    output_type: OutputType,
    runtime_config: EngineRuntimeConfig,
    options: GenerationOptions,
    target: DbtTarget | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    """Produce artifacts (in memory) and any render-stage issues.

    ``target``: the folder a dbt project goes into (an existing dbt project
    keeps its dbt_project.yml and packages.yml, spec D17).

    ``progress`` gets one `in_progress` event per artifact once the renderer
    has produced them (the renderers build the whole project at once).
    """
    if output_type == "dbt":
        rendered = _render_dbt(project_export, runtime_config, options, target)
    elif output_type == "json":
        rendered = _render_json(project_export, options)
    elif output_type == "dbml":
        rendered = _render_dbml(project_export, options)
    elif output_type == "sqlmesh":
        rendered = _render_sqlmesh(project_export, runtime_config, options)
    else:
        return _unsupported_output_type(output_type)
    _report_rendered(rendered[0], progress)
    return rendered


def _report_rendered(
    artifacts: list[GeneratedArtifact], progress: ProgressCallback | None
) -> None:
    """Emit one `in_progress` event per rendered artifact."""
    if progress is None:
        return
    total = len(artifacts)
    for current, artifact in enumerate(artifacts, start=1):
        emit(
            progress,
            stage="render",
            status="in_progress",
            message=f"Rendered {artifact.path or artifact.kind.replace('_', ' ')}",
            current=current,
            total=total,
            detail={
                "path": artifact.path,
                "kind": artifact.kind,
                "entity_type": artifact.entity_type,
                "entity_name": artifact.entity_name,
            },
        )


def _unsupported_output_type(
    output_type: str,
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    # Defensive: plan stage already rejects unsupported types.
    return (
        [],
        [
            make_issue(
                severity="error",
                code=Code.PLAN_UNSUPPORTED_OUTPUT_TYPE,
                stage="render",
                message=f"Unsupported output_type: {output_type}",
            )
        ],
    )


# ---------------------------------------------------------------------------
# dbt
# ---------------------------------------------------------------------------


def _render_dbt(
    project_export: ProjectExport,
    runtime_config: EngineRuntimeConfig,
    options: GenerationOptions,
    target: DbtTarget | None = None,
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    config = _build_dbt_config(runtime_config, options, target)
    template_resolver = TemplateResolver(
        use_db_templates=options.use_db_templates,
        templates_override=options.templates_override,
        framework="dbt",
    )

    # We always render into a temp tree so dry-runs cost no real-disk IO
    # past the temp directory, and so the write stage owns the final
    # placement. The DbtProjectGenerator writes files inline; we read them
    # back from the temp tree into in-memory artifacts here.
    with tempfile.TemporaryDirectory(prefix="turbovault-render-") as temp_dir:
        temp_root = Path(temp_dir)
        generator = DbtProjectGenerator(
            output_path=temp_root,
            config=config,
            template_resolver=template_resolver,
        )
        legacy_report = generator.generate(project_export)

        artifacts, path_issues = _collect_dbt_artifacts(temp_root, legacy_report)
        issues = _translate_dbt_issues(legacy_report)
        return artifacts, [*issues, *path_issues]


def _build_dbt_config(
    runtime_config: EngineRuntimeConfig,
    options: GenerationOptions,
    target: DbtTarget | None = None,
) -> GenerationConfig:
    """Translate runtime config + options into the legacy GenerationConfig
    the existing renderer still expects.

    Into an existing dbt project (``target`` keeps its project files), the
    project's models: block stands in for TurboVault's layer blocks.
    """
    keeps = target is not None and target.keeps_project_files
    project_name = (
        runtime_config.dbt_project_name
        or runtime_config.project_name
        or "turbovault_project"
    )
    return GenerationConfig(
        project_name=dbt_project_name(project_name),
        profile_name=runtime_config.profile_name,
        generate_satellite_v1_views=options.generate_satellite_v1_views,
        use_model_folders=(
            runtime_config.use_model_folders
            if options.use_model_folders is None
            else options.use_model_folders
        ),
        folder_config=FolderConfig(dict(runtime_config.folders or {})),
        add_default_tags=runtime_config.add_default_tags,
        satellite_v0_naming=runtime_config.satellite_v0_naming,
        satellite_v1_naming=runtime_config.satellite_v1_naming,
        record_tracking_satellite_naming=runtime_config.record_tracking_satellite_naming,
        effectivity_satellite_naming=runtime_config.effectivity_satellite_naming,
        create_zip=options.create_zip,
        stage_schema=runtime_config.stage_schema,
        rdv_schema=runtime_config.rdv_schema,
        bdv_schema=runtime_config.bdv_schema,
        # Passed through as-is: `render_vars_block` owns validating this, and
        # coercing it here (e.g. `dict(...)`) would turn a reportable bad value
        # into an unhandled TypeError before the renderer ever sees it.
        global_vars=runtime_config.global_vars,
        dbt_project_models=(
            target.models_block()
            if keeps
            else dict(runtime_config.dbt_project_models or {})
        ),
        dbt_project_settings=(
            project_yml.with_datavault4dbt_dispatch(
                runtime_config.dbt_project_settings,
                list(runtime_config.datavault4dbt_dispatch),
            )
            if runtime_config.datavault4dbt_dispatch
            else dict(runtime_config.dbt_project_settings or {})
        ),
        dbt_packages=[dict(package) for package in runtime_config.dbt_packages or []],
        write_project_files=not keeps,
        existing_variables=target.variables() if keeps else {},
        existing_packages=list(target.packages) if keeps else [],
        existing_resources=target.resources() if keeps else None,
        control_schema=runtime_config.control_schema,
        control_materialization=runtime_config.control_materialization,
        staging_materialization=runtime_config.staging_materialization,
        raw_vault_materialization=runtime_config.raw_vault_materialization,
        business_vault_materialization=runtime_config.business_vault_materialization,
        model_specific_materializations=runtime_config.model_specific_materializations,
        # Passed through as-is: the generator validates kinds and names.
        model_materializations=runtime_config.model_materializations,
        model_yaml=dict(runtime_config.model_yaml or {}),
        source_columns=runtime_config.source_columns,
        test_arguments=runtime_config.test_arguments,
        tests=dict(runtime_config.tests or {}),
        default_descriptions=runtime_config.default_descriptions,
        generate_profiles_yml=runtime_config.generate_profiles_yml,
        # Same as global_vars: `render_profiles_yml` owns validating this.
        profiles=runtime_config.profiles,
    )


# Map (entity_type, file extension) → ArtifactKind. The dbt generator's
# `GeneratedFile.entity_type` uses values like "hub", "link", "satellite",
# "satellite_view" (v1), "pit", "reference_table", "snapshot_control",
# "stage", "source", "project". Everything else falls through to
# "sql_model" / "yaml_schema" based on the file extension.
_PROJECT_KIND_BY_FILENAME: dict[str, ArtifactKind] = {
    "dbt_project.yml": "project_yml",
    "packages.yml": "packages_yml",
    "sources.yml": "sources_yml",
    "profiles.yml": "dbt_profiles",
}


def _collect_dbt_artifacts(
    temp_root: Path, legacy_report
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    """Read each file the legacy generator wrote back into a GeneratedArtifact.

    A file outside the temp tree is never turned into an artifact: its path
    relative to the project would start with ``..`` and the write stage would
    place it outside the output folder.
    """
    artifacts: list[GeneratedArtifact] = []
    issues: list[Issue] = []
    root = temp_root.resolve()
    for gf in legacy_report.files:
        if not gf.path.resolve().is_relative_to(root):
            issues.append(
                make_issue(
                    severity="error",
                    code=Code.WRITE_PATH_OUTSIDE_OUTPUT,
                    stage="render",
                    message=f"Refused a generated file outside the project: {gf.path}",
                    entity=_entity_ref_or_none(gf.entity_type, gf.entity_name),
                )
            )
            continue
        try:
            content = gf.path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning("Failed to read rendered file %s: %s", gf.path, exc)
            content = ""
        relative = str(gf.path.relative_to(temp_root)).replace("\\", "/")
        kind = _kind_for_file(gf)
        artifacts.append(
            GeneratedArtifact(
                kind=kind,
                entity_type=gf.entity_type or None,
                entity_name=gf.entity_name or None,
                # `path` here is a RELATIVE path; the write stage will
                # rebase it under output_path (or null it out for dry-run).
                path=relative,
                size_bytes=len(content.encode("utf-8")),
                content=content,
            )
        )
    return artifacts, issues


def _kind_for_file(gf) -> ArtifactKind:
    filename = gf.path.name
    if filename in _PROJECT_KIND_BY_FILENAME:
        return _PROJECT_KIND_BY_FILENAME[filename]
    if gf.file_type == "yaml":
        return "yaml_schema"
    return "sql_model"


# Legacy error codes that are not template-render failures and deserve their
# own stable code. Everything else falls through to render.template_render_failed.
_LEGACY_ERROR_CODE_MAP: dict[str, str] = {
    "VAR_001": Code.RENDER_INVALID_GLOBAL_VARS,
    "PRF_001": Code.RENDER_INVALID_PROFILES,
    "PRF_002": Code.RENDER_LITERAL_SECRET_IN_PROFILE,
    "MAT_001": Code.RENDER_INVALID_MATERIALIZATION,
    "PTH_002": Code.RENDER_UNSAFE_PATH,
}

# Legacy warning codes surfaced as warnings: YML_001 ("SQL but no YAML"),
# TPL_003 (a stage template that predates pre-stages), PST_001 (a pre-stage
# the dbt project must contain), PST_002 (a snapshot control's v0 model it
# must contain) and PRJ_00x (what a kept dbt_project.yml / packages.yml lacks).
_LEGACY_WARNING_CODE_MAP: dict[str, str] = {
    "YML_001": Code.RENDER_TEMPLATE_NOT_FOUND,
    "TPL_003": Code.RENDER_TEMPLATE_OUTDATED,
    "PST_001": Code.RENDER_PRESTAGE_MAINTAINED_IN_DBT,
    "PST_002": Code.RENDER_SNAPSHOT_V0_MAINTAINED_IN_DBT,
    "PRJ_002": Code.RENDER_PROJECT_NEEDS_PACKAGE,
    "PRJ_003": Code.RENDER_PROJECT_NEEDS_VARS,
    "PRJ_004": Code.RENDER_PROJECT_MATERIALIZATION_DIFFERS,
}
# Legacy notes surfaced as infos with a code of their own.
_LEGACY_INFO_CODE_MAP: dict[str, str] = {
    "PRJ_001": Code.RENDER_PROJECT_FILES_KEPT,
}


def _translate_dbt_issues(legacy_report) -> list[Issue]:
    """Convert legacy GenerationError/Warning into structured render issues."""
    issues: list[Issue] = []
    for err in legacy_report.errors:
        issues.append(
            make_issue(
                severity="error",
                code=_LEGACY_ERROR_CODE_MAP.get(
                    err.code, Code.RENDER_TEMPLATE_RENDER_FAILED
                ),
                stage="render",
                message=err.message,
                entity=_entity_ref_or_none(err.entity_type, err.entity_name),
            )
        )
    for warn in legacy_report.warnings:
        # Legacy warnings worth surfacing as warnings have their own code;
        # everything else maps to render.entity_skipped (info).
        warning_code = _LEGACY_WARNING_CODE_MAP.get(warn.code)
        issues.append(
            make_issue(
                severity="warning" if warning_code else "info",
                code=warning_code
                or _LEGACY_INFO_CODE_MAP.get(warn.code)
                or Code.RENDER_ENTITY_SKIPPED,
                stage="render",
                message=warn.message,
                entity=_entity_ref_or_none(warn.entity_type, warn.entity_name),
            )
        )
    for skipped in legacy_report.skipped:
        issues.append(
            make_issue(
                severity="info",
                code=Code.RENDER_ENTITY_SKIPPED,
                stage="render",
                message=f"Skipped: {skipped.reason}",
                entity=_entity_ref_or_none(skipped.entity_type, skipped.entity_name),
            )
        )
    return issues


def _entity_ref_or_none(entity_type: str, entity_name: str) -> EntityRef | None:
    if not entity_type or not entity_name:
        return None
    return EntityRef(type=entity_type, name=entity_name)


# ---------------------------------------------------------------------------
# SQLMesh
# ---------------------------------------------------------------------------


def _render_sqlmesh(
    project_export: ProjectExport,
    runtime_config: EngineRuntimeConfig,
    options: GenerationOptions,
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    template_resolver = TemplateResolver(
        use_db_templates=options.use_db_templates,
        templates_override=options.templates_override,
        framework="sqlmesh",
    )
    return render_sqlmesh(project_export, runtime_config, options, template_resolver)


# ---------------------------------------------------------------------------
# JSON / DBML
# ---------------------------------------------------------------------------


def _render_json(
    project_export: ProjectExport, options: GenerationOptions
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    try:
        content = JSONExporter(indent=2).export(project_export)
    except Exception as exc:
        return (
            [],
            [
                make_issue(
                    severity="error",
                    code=Code.RENDER_TEMPLATE_RENDER_FAILED,
                    stage="render",
                    message=f"JSON export failed: {exc}",
                )
            ],
        )
    return (
        [
            GeneratedArtifact(
                kind="json_export",
                path=None,
                size_bytes=len(content.encode("utf-8")),
                content=content,
            )
        ],
        [],
    )


def _render_dbml(
    project_export: ProjectExport, options: GenerationOptions
) -> tuple[list[GeneratedArtifact], list[Issue]]:
    try:
        content = DBMLExporter().export(project_export)
    except Exception as exc:
        return (
            [],
            [
                make_issue(
                    severity="error",
                    code=Code.RENDER_TEMPLATE_RENDER_FAILED,
                    stage="render",
                    message=f"DBML export failed: {exc}",
                )
            ],
        )
    return (
        [
            GeneratedArtifact(
                kind="dbml_export",
                path=None,
                size_bytes=len(content.encode("utf-8")),
                content=content,
            )
        ],
        [],
    )
