"""Snapshot controls whose v0 model the dbt project builds; PITs reading
satellites' v1 views; PITs without the clean-up hook (spec D52).

A logic model (control_snap_v1) may read a v0 model the project builds
without datavault4dbt, e.g. a calendar of its own. The control is created
from the logic model and keeps the v0 model as the dbt project's: TurboVault
generates the logic model only, and generation warns that the dbt project
must contain the v0 model. A PIT listing the satellites' v1 views reads them
after generation too. A PIT without datavault4dbt's clean-up hook, which
TurboVault's template writes by default, comes back without it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.imports.dbt.test_dbt_mapping import (
    CONTROL_V1,
    CUSTOMER_PIT,
    codes,
    import_shop,
    map_manifest,
    model,
    names,
    shop,
)

pytestmark = pytest.mark.django_db

# The dates, built without datavault4dbt
SNAPSHOT_DATES = model(
    "snapshot_dates",
    "select cast(calendar_date as datetime2) as sdts, 1 as is_active "
    "from {{ ref('stg__crm__customer') }}",
    folder="models/control",
)
CONTROL_LOGIC = model(
    "control_snap_v1",
    CONTROL_V1[1]["raw_code"].replace(
        "control_snap_v0: control_snap_v0", "control_snap_v0: snapshot_dates"
    ),
    folder="models/control",
)


def _manifest(tmp_path: Path, *extra) -> Path:
    return shop(tmp_path, SNAPSHOT_DATES, CONTROL_LOGIC, *extra)


def test_a_control_on_the_projects_own_dates_keeps_them_in_dbt(tmp_path):
    domain, issues = map_manifest(_manifest(tmp_path))

    control = domain.snapshot_controls["control_snap"]
    assert control.v0_maintained_in_dbt is True
    assert names(control.outputs) == {"snapshot_control_v0": "snapshot_dates"}
    assert [(r.column_name, r.component) for r in control.logic_rules] == [
        ("is_active", "daily"),
        ("is_active", "beginning_of_year"),
    ]
    (warning,) = [i for i in issues if i.code == "dbt.snapshot_v0_maintained_in_dbt"]
    assert warning.severity == "warning"
    assert warning.location.parameter == "control_snap_v0"
    assert warning.message == (
        "Snapshot control 'control_snap_v1' reads 'snapshot_dates', which builds "
        "the snapshot dates without datavault4dbt: TurboVault keeps it as a model "
        "of the dbt project (it doesn't generate it) and generates "
        "'control_snap_v1' from it"
    )
    # The v0 model belongs to the control: not reported as left unmapped
    assert not [
        i
        for i in issues
        if i.code == "dbt.model_not_mapped"
        and i.location.node_id == "model.shop.snapshot_dates"
    ]


def test_a_logic_model_on_an_unknown_model_is_still_unresolved(tmp_path):
    logic = model(
        "control_snap_v1",
        CONTROL_LOGIC[1]["raw_code"].replace("snapshot_dates", "missing_dates"),
        folder="models/control",
    )

    domain, issues = map_manifest(shop(tmp_path, logic))

    assert domain.snapshot_controls == {}
    assert "dbt.reference_unresolved" in codes(issues)


def test_a_pit_listing_v1_views_reads_them(tmp_path):
    domain, _ = map_manifest(_manifest(tmp_path, CUSTOMER_PIT))

    pit = domain.pits["customer_pit"]
    assert pit.snapshot_control_name == "control_snap"
    assert pit.reads_satellite_v1 is True


def test_a_pit_listing_v0_models_reads_them(tmp_path):
    pit = model(
        "customer_pit",
        CUSTOMER_PIT[1]["raw_code"].replace("customer_s_v1", "customer_s_v0"),
        folder="models/business_vault",
    )

    domain, _ = map_manifest(_manifest(tmp_path, pit))

    assert domain.pits["customer_pit"].reads_satellite_v1 is False


def test_a_pit_without_the_clean_up_hook_stores_it_empty(tmp_path):
    domain, _ = map_manifest(_manifest(tmp_path, CUSTOMER_PIT))

    assert domain.pits["customer_pit"].outputs["pit"].config == {"post_hook": []}


def test_the_control_and_pit_generate_as_they_were(tmp_path, project):
    """Not the v0 model, the logic model reading it, the PIT reading the
    v1 view without a clean-up hook."""
    from engine.services.generation import generate

    report = import_shop(
        project, _manifest(tmp_path, CUSTOMER_PIT), skip_snapshots=False
    )
    assert report.status == "success", [
        i.message for i in report.issues if i.severity == "error"
    ]

    output = tmp_path / "generated"
    generated = generate(project=project, output_type="dbt", output_path=output)

    files = {path.name for path in output.rglob("*.sql")}
    assert "control_snap_v1.sql" in files
    assert not {"snapshot_dates.sql", "control_snap_v0.sql"} & files
    logic = next(output.rglob("control_snap_v1.sql")).read_text(encoding="utf-8")
    assert "control_snap_v0: snapshot_dates\n" in logic
    (warning,) = [
        i
        for i in generated.issues
        if i.code == "render.snapshot_control.v0_maintained_in_dbt"
    ]
    assert "'snapshot_dates' isn't generated" in warning.message

    pit = next(output.rglob("customer_pit.sql")).read_text(encoding="utf-8")
    assert re.search(r"sat_names:\n\s+- customer_s_v1\n", pit), pit
    assert "clean_up_pit" not in pit


def test_the_dbt_project_generated_into_has_the_v0_model(tmp_path, project):
    """Into the dbt project that has it (spec D17), nothing is reported."""
    from engine.services.generation import generate

    import_shop(project, _manifest(tmp_path), skip_snapshots=False)
    root = tmp_path / "dbt"
    (root / "models" / "control").mkdir(parents=True)
    (root / "dbt_project.yml").write_text("name: shop\n", encoding="utf-8")
    (root / "models" / "control" / "snapshot_dates.sql").write_text(
        "select 1\n", encoding="utf-8"
    )

    report = generate(project=project, output_type="dbt", output_path=root)

    assert "render.snapshot_control.v0_maintained_in_dbt" not in [
        i.code for i in report.issues
    ]
    assert (root / "models" / "control" / "snapshot_dates.sql").read_text(
        encoding="utf-8"
    ) == "select 1\n"
