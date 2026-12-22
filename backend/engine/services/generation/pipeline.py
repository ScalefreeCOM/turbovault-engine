"""
Pipeline orchestrator for the generation pipeline.

Glues the six stages together, owns error-strategy / dry-run semantics,
emits progress events, captures per-stage timings, and persists a
`GenerationRun` audit row. Public callers should use the
`generate()` function exported from `engine.services.generation`
rather than calling this directly.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engine.models import GenerationRun, Project
from engine.services.config_loader import ConfigValidationError
from engine.services.generation.dbt_target import inspect_target
from engine.services.generation.errors import Code, PipelineAbort, make_issue
from engine.services.generation.name_skips import (
    blocks_generation,
    leave_out_name_errors,
)
from engine.services.generation.progress import ProgressCallback, emit
from engine.services.generation.stages.build import (
    build_export,
    entity_counts,
    whole_project_names,
)
from engine.services.generation.stages.plan import build_plan
from engine.services.generation.stages.render import render
from engine.services.generation.stages.validate import validate
from engine.services.generation.sqlmesh_dialect import check_kept_scaffold_files
from engine.services.generation.stages.write import write_artifacts, written_files
from engine.services.generation.types import (
    GeneratedArtifact,
    GenerationOptions,
    GenerationPlan,
    GenerationReport,
    GenerationStatus,
    Issue,
    OutputType,
)
from engine.services.runtime_config import EngineRuntimeConfig, resolve_runtime_config

# Render errors that reject the caller's project-level input before the
# generator writes anything. They are fatal under every error strategy.
_PROJECT_INPUT_ERROR_CODES = frozenset(
    {
        Code.RENDER_INVALID_GLOBAL_VARS,
        Code.RENDER_INVALID_PROFILES,
        Code.RENDER_LITERAL_SECRET_IN_PROFILE,
        Code.RENDER_INVALID_MATERIALIZATION,
    }
)


def run_pipeline(
    *,
    project: Project,
    output_type: OutputType,
    output_path: Path | None,
    runtime_config: EngineRuntimeConfig | None,
    options: GenerationOptions | None,
    progress: ProgressCallback | None,
) -> GenerationReport:
    """Execute the full pipeline and always return a structured report.

    The function never raises (modulo programming bugs that route into
    an `internal.bug` issue). Callers inspect `report.status` /
    `report.issues` to decide what to do next.

    The exception: a `BaseException` raised by the `progress` callback (to
    stop the run at a safe point) propagates unchanged. The run then has no
    report and no `GenerationRun` row, and files already written stay.
    """
    options = options or GenerationOptions()
    started_at = _now()
    timings: dict[str, int] = {}
    issues: list[Issue] = []
    artifacts: list[GeneratedArtifact] = []
    plan_for_report = GenerationPlan(output_type=output_type, files_planned=0)
    run_id = uuid.uuid4()

    try:
        # An invalid config.yml stops the run here rather than generating
        # with every setting silently reset to its default.
        runtime_config = resolve_runtime_config(project, runtime_config)

        # -------------------- 1. Build --------------------
        emit(
            progress, stage="build", status="started", message="Building project export"
        )
        t0 = time.perf_counter()
        project_export = build_export(
            project=project, runtime_config=runtime_config, options=options
        )
        timings["build"] = _ms(t0)
        emit(
            progress,
            stage="build",
            status="done",
            message="Build complete",
            detail=(
                {"entities": entity_counts(project_export)}
                if progress is not None
                else None
            ),
        )

        # -------------------- 2. Validate --------------------
        emit(progress, stage="validate", status="started", message="Validating model")
        t0 = time.perf_counter()
        validate_issues = validate(
            project_export=project_export,
            options=options,
            global_vars=runtime_config.global_vars,
            whole_project=whole_project_names(project, runtime_config, options),
        )
        issues.extend(validate_issues)
        timings["validate"] = _ms(t0)
        emit(
            progress,
            stage="validate",
            status="done",
            message="Validation complete",
            detail=_issue_counts(validate_issues) if progress is not None else None,
        )

        # Templates rely on valid names: best_effort leaves out what has, or
        # depends on, a name error; an invalid schema leaves nothing.
        if options.error_strategy == "best_effort":
            project_export, left_out_issues = leave_out_name_errors(
                project_export, validate_issues
            )
            issues.extend(left_out_issues)

        if blocks_generation(validate_issues) or (
            options.error_strategy == "fail_fast"
            and any(i.severity == "error" for i in validate_issues)
        ):
            return _finalize(
                project=project,
                output_type=output_type,
                output_path=output_path,
                options=options,
                plan=plan_for_report,
                artifacts=[],
                issues=issues,
                started_at=started_at,
                timings=timings,
                run_id=run_id,
                progress=progress,
            )

        # -------------------- 3. Plan --------------------
        emit(progress, stage="plan", status="started", message="Building plan")
        t0 = time.perf_counter()
        plan, filtered_export, plan_issues = build_plan(
            project_export=project_export,
            output_type=output_type,
            options=options,
            generate_profiles_yml=runtime_config.generate_profiles_yml,
        )
        plan_for_report = plan
        issues.extend(plan_issues)
        timings["plan"] = _ms(t0)
        emit(
            progress,
            stage="plan",
            status="done",
            message="Plan ready",
            detail=(
                {
                    "files_planned": plan.files_planned,
                    "by_entity_type": dict(plan.by_entity_type),
                }
                if progress is not None
                else None
            ),
        )

        if options.error_strategy == "fail_fast" and any(
            i.severity == "error" for i in plan_issues
        ):
            return _finalize(
                project=project,
                output_type=output_type,
                output_path=output_path,
                options=options,
                plan=plan_for_report,
                artifacts=[],
                issues=issues,
                started_at=started_at,
                timings=timings,
                run_id=run_id,
                progress=progress,
            )

        # -------------------- 4. Render --------------------
        emit(
            progress,
            stage="render",
            status="started",
            message=f"Rendering {output_type}",
        )
        t0 = time.perf_counter()
        # The folder a dbt project goes into: an existing dbt project keeps
        # its dbt_project.yml and packages.yml (spec D17)
        target = (
            inspect_target(output_path, write_project_files=options.write_project_files)
            if output_type == "dbt"
            else None
        )
        rendered, render_issues = render(
            project_export=filtered_export,
            output_type=output_type,
            runtime_config=runtime_config,
            options=options,
            target=target,
            progress=progress,
        )
        artifacts = rendered
        issues.extend(render_issues)
        timings["render"] = _ms(t0)
        emit(
            progress,
            stage="render",
            status="done",
            message="Render complete",
            detail={"files": len(rendered)} if progress is not None else None,
        )

        # A rejected project-level input (vars block, profiles) means the
        # renderer produced nothing, so writing would only zip an earlier
        # run's output. Stop before the write stage whatever the strategy.
        if any(
            i.severity == "error"
            and (
                options.error_strategy == "fail_fast"
                or i.code in _PROJECT_INPUT_ERROR_CODES
            )
            for i in render_issues
        ):
            return _finalize(
                project=project,
                output_type=output_type,
                output_path=output_path,
                options=options,
                plan=plan_for_report,
                artifacts=[],
                issues=issues,
                started_at=started_at,
                timings=timings,
                run_id=run_id,
                progress=progress,
            )

        # -------------------- 5. Write --------------------
        emit(
            progress,
            stage="write",
            status="started",
            message="Dry run: skipping write" if options.dry_run else "Writing files",
        )
        t0 = time.perf_counter()
        if output_type == "sqlmesh" and not options.dry_run and output_path:
            # config.yaml / config.json / requirements.txt are write-once. Check
            # before writing, while the rendered content is still available, so
            # kept files that disagree with this run are flagged.
            issues.extend(
                check_kept_scaffold_files(
                    output_path,
                    runtime_config,
                    rendered_config_json=_rendered_content(artifacts, "config.json"),
                )
            )
        artifacts, write_issues = write_artifacts(
            artifacts=artifacts,
            output_type=output_type,
            output_path=output_path,
            options=options,
            progress=progress,
            keep_unchanged=runtime_config.keep_unchanged_files,
        )
        issues.extend(write_issues)
        timings["write"] = _ms(t0)
        emit(
            progress,
            stage="write",
            status="done",
            message="Write complete",
            detail=_write_summary(artifacts, options) if progress is not None else None,
        )

    except PipelineAbort as abort:
        issues.append(abort.issue)
    except ConfigValidationError as exc:
        issues.append(
            make_issue(
                severity="error",
                code=Code.BUILD_PROJECT_LOAD_FAILED,
                stage="build",
                message=str(exc),
            )
        )
    except Exception as exc:  # pragma: no cover - last-resort safety net
        issues.append(
            make_issue(
                severity="error",
                code=Code.INTERNAL_BUG,
                stage="report",
                message=f"Unhandled internal error: {exc.__class__.__name__}: {exc}",
            )
        )

    return _finalize(
        project=project,
        output_type=output_type,
        output_path=output_path,
        options=options,
        plan=plan_for_report,
        artifacts=artifacts,
        issues=issues,
        started_at=started_at,
        timings=timings,
        run_id=run_id,
        progress=progress,
    )


# ---------------------------------------------------------------------------
# Finalization
# ---------------------------------------------------------------------------


def _finalize(
    *,
    project: Project,
    output_type: OutputType,
    output_path: Path | None,
    options: GenerationOptions,
    plan: GenerationPlan,
    artifacts: list[GeneratedArtifact],
    issues: list[Issue],
    started_at: datetime,
    timings: dict[str, int],
    run_id,
    progress: ProgressCallback | None,
) -> GenerationReport:
    finished_at = _now()
    status = _determine_status(
        is_dry_run=options.dry_run, issues=issues, artifacts=artifacts
    )
    report = GenerationReport(
        generation_run_id=run_id,
        project_id=project.project_id,
        output_type=output_type,
        status=status,
        is_dry_run=options.dry_run,
        started_at=started_at,
        finished_at=finished_at,
        timings_ms=timings,
        options=options,
        plan=plan,
        artifacts=artifacts,
        issues=issues,
    )

    try:
        _persist_run(project=project, report=report, output_path=output_path)
    except Exception:
        # Audit row persistence must never alter the user-facing report.
        pass

    emit(progress, stage="report", status="done", message=f"Generation {status}")
    return report


def _determine_status(
    *,
    is_dry_run: bool,
    issues: list[Issue],
    artifacts: list[GeneratedArtifact],
) -> GenerationStatus:
    has_errors = any(i.severity == "error" for i in issues)
    if not has_errors:
        return "success"
    if is_dry_run:
        return "validation_failed"
    files_written = any(a.path for a in artifacts)
    if files_written:
        return "partial_success"
    return "validation_failed"


def _persist_run(
    *, project: Project, report: GenerationReport, output_path: Path | None
) -> None:
    GenerationRun.objects.create(
        generation_run_id=report.generation_run_id,
        project=project,
        status=report.status,
        is_dry_run=report.is_dry_run,
        output_type=report.output_type,
        output_path=str(output_path) if output_path else "",
        error_strategy=report.options.error_strategy,
        report=report.model_dump(mode="json"),
        error_count=report.error_count,
        warning_count=report.warning_count,
        files_generated=report.files_generated,
        started_at=report.started_at,
        finished_at=report.finished_at,
    )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ms(start_perf: float) -> int:
    return int((time.perf_counter() - start_perf) * 1000)


def _rendered_content(artifacts: list[GeneratedArtifact], path: str) -> str | None:
    """Return the rendered content of the artifact at relative *path*, if any."""
    return next((a.content for a in artifacts if a.path == path), None)


def _issue_counts(issues: list[Issue]) -> dict[str, Any]:
    """A stage's errors and warnings, for its `done` event."""
    return {
        "errors": sum(1 for i in issues if i.severity == "error"),
        "warnings": sum(1 for i in issues if i.severity == "warning"),
    }


def _write_summary(
    artifacts: list[GeneratedArtifact], options: GenerationOptions
) -> dict[str, Any]:
    """The files the write stage wrote and their bytes (none on a dry run)."""
    if options.dry_run:
        return {"files": 0, "size_bytes": 0}
    files = written_files(artifacts)
    return {"files": len(files), "size_bytes": sum(a.size_bytes for a in files)}
