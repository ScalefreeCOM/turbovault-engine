"""
Stage 1 — Build.

Reads the Django ORM into a `ProjectExport` (target-agnostic Pydantic
model). Wraps the existing `ModelBuilder`; any failure here is fatal —
nothing downstream can do anything without an export — and surfaces as
`build.project_load_failed` or `build.export_inconsistent`.
"""

from __future__ import annotations

from engine.models import Project
from engine.services.export.builder import (
    ExportScope,
    ModelBuilder,
    WholeProjectNames,
    scope_of,
)
from engine.services.export.models import ProjectExport
from engine.services.generation.errors import Code, PipelineAbort, make_issue
from engine.services.generation.types import GenerationOptions, IssueLocation
from engine.services.runtime_config import EngineRuntimeConfig


def build_export(
    *,
    project: Project,
    runtime_config: EngineRuntimeConfig,
    options: GenerationOptions,
) -> ProjectExport:
    """Assemble the `ProjectExport` for `project`.

    Raises `PipelineAbort` on any failure so the runner can finalize the
    report cleanly. The pipeline cannot recover from a missing export, so
    even `best_effort` mode aborts at this stage.
    """
    builder = ModelBuilder(project, runtime_config=runtime_config)
    try:
        return builder.build(
            export_sources=runtime_config.export_sources,
            generate_tests=runtime_config.generate_tests,
            generate_dbml=runtime_config.generate_dbml,
            scope=build_scope(project, options),
        )
    except Exception as exc:
        raise PipelineAbort(
            make_issue(
                severity="error",
                code=Code.BUILD_EXPORT_INCONSISTENT,
                stage="build",
                message=f"Could not assemble project export: {exc}",
                location=IssueLocation(),
                suggestion=(
                    "Open the project in the metadata editor and check that "
                    "every hub/link/satellite is fully wired (parent set, "
                    "source mappings present, hashkey naming resolvable)."
                ),
            )
        ) from exc


def build_scope(project: Project, options: GenerationOptions) -> ExportScope | None:
    """What a build with ``options`` reads: a scope for ``build_selected_only``
    with an ``only_entities`` selection, else None (the whole project)."""
    selection = options.entity_selection
    if (
        not options.build_selected_only
        or selection is None
        or not selection.only_entities
    ):
        return None
    return scope_of(project, ((ref.type, ref.name) for ref in selection.only_entities))


def whole_project_names(
    project: Project, runtime_config: EngineRuntimeConfig, options: GenerationOptions
) -> WholeProjectNames | None:
    """The whole project's names for validating a scoped build's export, or
    None when ``options`` build the whole project anyway."""
    if build_scope(project, options) is None:
        return None
    builder = ModelBuilder(project, runtime_config=runtime_config)
    return builder.whole_project_names(options.generate_satellite_v1_views)


def entity_counts(project_export: ProjectExport) -> dict[str, int]:
    """What the export holds, by entity type (every type present).

    Named as `GenerationPlan.by_entity_type` names them: ``source`` counts
    source systems.
    """
    return {
        "source": len(project_export.sources),
        "source_table": sum(len(system.tables) for system in project_export.sources),
        "prestage": len(project_export.prestages),
        "stage": len(project_export.stages),
        "hub": len(project_export.hubs),
        "link": len(project_export.links),
        "satellite": len(project_export.satellites),
        "pit": len(project_export.pits),
        "reference_table": len(project_export.reference_tables),
        "snapshot_control": len(project_export.snapshot_controls),
    }
