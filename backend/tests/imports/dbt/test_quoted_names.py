"""Column names a dbt project writes in identifier quotes (spec D49).

datavault4dbt quotes column names itself in most macros, but ``sat_v0``
writes its payload as given (on every warehouse but Snowflake), so a project
writes a reserved word quoted there: ``'[from]'`` on SQL Server and other T-SQL warehouses.
Some also quote where datavault4dbt already does (``'"Index"'`` in a Hub).

The import reads such a name as the column without the quotes. A standard
satellite's column keeps the quoting (``payload_quoting``), which generation
writes back.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.imports.dbt.test_dbt_mapping import (
    codes,
    dv,
    import_shop,
    map_manifest,
    model,
    source,
    write_manifest,
)

pytestmark = pytest.mark.django_db

CONTRACT = source("crm", "contract", ["Index", "from", "to", "NOTE", "LOAD_TS"])

STG_CONTRACT = model(
    "stg__crm__contract",
    dv(
        "stage",
        """
        source_model:
            crm: contract
        ldts: LOAD_TS
        rsrc: '!crm'
        hashed_columns:
            hk_contract_h:
                - Index
            hd_contract_s:
                is_hashdiff: true
                columns:
                    - from
                    - to
                    - NOTE
        """,
    ),
    folder="models/staging",
)
CONTRACT_H = model(
    "contract_h",
    dv(
        "hub",
        """
        hashkey: hk_contract_h
        business_keys:
            - '"Index"'
        source_models:
            stg__crm__contract:
                bk_columns: ['"Index"']
        """,
    ),
)
CONTRACT_S = model(
    "contract_s_v0",
    dv(
        "sat_v0",
        """
        source_model: stg__crm__contract
        parent_hashkey: hk_contract_h
        src_hashdiff: hd_contract_s
        src_payload:
            - '[from]'
            - '[to]'
            - NOTE
        """,
    ),
)


def _contract(tmp_path: Path, *extra) -> Path:
    return write_manifest(
        tmp_path, [STG_CONTRACT, CONTRACT_H, CONTRACT_S, *extra], [CONTRACT]
    )


def test_quoted_names_are_the_columns_without_their_quotes(tmp_path):
    domain, issues = map_manifest(_contract(tmp_path))

    table = domain.source_systems["crm"].tables["crm|contract"]
    assert sorted(c.name for c in table.columns.values()) == sorted(
        ["Index", "from", "to", "NOTE", "LOAD_TS"]
    )
    assert "dbt.column_unknown" not in codes(issues)
    assert "dbt.hash_inputs_differ" not in codes(issues)

    hub = domain.hubs["contract_h"]
    (key,) = hub.columns
    assert key.name == "Index"
    assert [m.source_column_name for m in key.source_mappings] == ["Index"]


def test_a_standard_satellite_keeps_the_quoting_of_its_payload(tmp_path):
    domain, _ = map_manifest(_contract(tmp_path))

    sat = domain.satellites["contract_s"]
    assert [
        (
            c.source_column_name,
            c.target_column_name,
            c.payload_quoting,
            c.include_in_delta_detection,
        )
        for c in sat.columns
    ] == [
        ("from", None, "brackets", True),
        ("to", None, "brackets", True),
        ("NOTE", None, "", True),
    ]


def test_other_satellites_keep_no_quoting(tmp_path):
    """ma_sat_v0 quotes its payload itself: quotes there say nothing."""
    ma = model(
        "contract_ms_v0",
        dv(
            "ma_sat_v0",
            """
            source_model: stg__crm__contract
            parent_hashkey: hk_contract_h
            src_hashdiff: hd_contract_s
            src_ma_key: '"NOTE"'
            src_payload:
                - '"from"'
                - '`to`'
            """,
        ),
    )

    domain, _ = map_manifest(_contract(tmp_path, ma))

    sat = domain.satellites["contract_ms"]
    assert [
        (c.source_column_name, c.is_multi_active_key, c.payload_quoting)
        for c in sat.columns
    ] == [("from", False, ""), ("to", False, ""), ("NOTE", True, "")]


def test_the_quoting_is_stored_and_generated_back(tmp_path, project):
    from engine.models import SatelliteColumn
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions

    result = import_shop(project, _contract(tmp_path))
    assert result.status != "failed", result.issues

    stored = {
        c.staging_column.physical_name: c.payload_quoting
        for c in SatelliteColumn.objects.filter(satellite__project=project)
    }
    assert stored == {"from": "brackets", "to": "brackets", "NOTE": ""}

    report = generate(
        project=project,
        output_type="dbt",
        output_path=tmp_path / "out",
        options=GenerationOptions(),
    )
    files = {
        Path(a.path).name: Path(a.path).read_text(encoding="utf-8")
        for a in report.artifacts
        if a.path
    }
    satellite = files["contract_s_v0.sql"]
    assert '- "[from]"' in satellite and '- "[to]"' in satellite
    assert "- NOTE" in satellite
    # datavault4dbt quotes the names itself everywhere else
    stage = files["stg__crm__contract.sql"]
    assert "- from" in stage and "[from]" not in stage
    assert "Index" in files["contract_h.sql"]
    assert '"Index"' not in files["contract_h.sql"]
    assert "render.template_outdated" not in [issue.code for issue in report.issues]
