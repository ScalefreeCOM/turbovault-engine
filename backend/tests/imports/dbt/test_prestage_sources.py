"""The dbt sources no stage reads (spec D37).

Every source table the project declares is imported: pre-stages, prejoins
and the project's other models read them, so TurboVault's sources.yml must
go on declaring them. One no stage reads gets no stage of its own
(``generate_stage`` off). A pre-stage records the source tables its model
reads, directly or through other models (``reads``). A package's sources
and those in an excluded folder stay out.
"""

from __future__ import annotations

import pytest

from tests.imports.dbt.test_dbt_mapping import (
    CUSTOMER,
    PROJECT,
    STG_CUSTOMER,
    dv,
    import_shop,
    map_manifest,
    model,
    names,
    source,
    write_manifest,
)

pytestmark = pytest.mark.django_db

ADDRESS = source("crm", "address", ["CUSTOMER_ID", "STREET", "LOAD_TS"])
COUNTRY = source("geo", "country", ["CODE", "NAME"])
PREP_ADDRESS = model(
    "pstg__crm__address",
    "select * from {{ source('crm', 'address') }}",
    folder="models/staging/prep",
)
STG_ADDRESS = model(
    "stg__crm__address",
    dv(
        "stage",
        """
        source_model: pstg__crm__address
        ldts: LOAD_TS
        rsrc: '!crm'
        """,
    ),
    folder="models/staging",
)


def tables(domain) -> dict[str, object]:
    return {
        f"{system.name}.{table.physical_name}": table
        for system in domain.source_systems.values()
        for table in system.tables.values()
    }


def issues_of(issues, code: str) -> list:
    return [issue for issue in issues if issue.code == code]


def test_the_source_a_prestage_reads_is_declared_without_a_stage(tmp_path):
    path = write_manifest(
        tmp_path,
        [STG_CUSTOMER, STG_ADDRESS, PREP_ADDRESS],
        [CUSTOMER, ADDRESS],
        parent_map={PREP_ADDRESS[0]: [ADDRESS[0]]},
    )

    domain, issues = map_manifest(path)

    found = tables(domain)
    # The pre-stage has its stage, and reads the dbt source. The pattern
    # would name its table 'address', the dbt source's name: it is named
    # after its model, and its models keep the dbt project's names.
    prestage = found["crm.pstg__crm__address"]
    assert (prestage.table_type, prestage.generate_stage) == ("prestage", True)
    assert prestage.reads == ["crm|address"]
    assert names(prestage.outputs) == {
        "prestage": "pstg__crm__address",
        "stage": "stg__crm__address",
    }
    # The dbt source: a physical table without a stage, with its columns
    address = found["crm.address"]
    assert (address.table_type, address.generate_stage) == ("physical", False)
    assert set(address.columns) == {"customer_id", "street", "load_ts"}
    # A table a stage reads keeps its stage
    assert found["crm.customer"].generate_stage is True
    (note,) = issues_of(issues, "dbt.sources_without_stage")
    assert note.severity == "info"
    assert "1 source table without a stage" in note.message
    assert "crm.address" in note.message


def test_a_prestage_reads_the_sources_behind_other_models(tmp_path):
    base = model(
        "base_address",
        "select * from {{ source('crm', 'address') }} "
        "join {{ source('geo', 'country') }} using (code)",
        folder="models/base",
    )
    prep = model(
        "pstg__crm__address",
        "select * from {{ ref('base_address') }}",
        folder="models/staging/prep",
    )
    path = write_manifest(
        tmp_path,
        [STG_ADDRESS, prep, base],
        [ADDRESS, COUNTRY],
        parent_map={prep[0]: [base[0]], base[0]: [ADDRESS[0], COUNTRY[0]]},
    )

    domain, _ = map_manifest(path)

    found = tables(domain)
    assert sorted(found["crm.pstg__crm__address"].reads) == [
        "crm|address",
        "geo|country",
    ]
    assert found["geo.country"].generate_stage is False


def test_every_source_of_the_project_is_declared(tmp_path):
    unread = source("billing", "invoice", ["INVOICE_ID"])
    path = write_manifest(tmp_path, [STG_CUSTOMER], [CUSTOMER, unread])

    domain, _ = map_manifest(path)

    found = tables(domain)
    assert found["billing.invoice"].generate_stage is False
    assert found["crm.customer"].generate_stage is True


def test_a_packages_sources_and_an_excluded_folders_stay_out(tmp_path):
    from engine.services.imports.dbt.parser import parse_dbt
    from engine.services.imports.types import DbtSource

    package_uid, package_node = source("vendor", "rates", ["CODE"])
    package_uid = package_uid.replace(f"source.{PROJECT}.", "source.shared.")
    package_source = (package_uid, {**package_node, "package_name": "shared"})
    excluded_uid, excluded_node = source("legacy", "orders", ["ID"])
    excluded = (
        excluded_uid,
        {**excluded_node, "original_file_path": "models/legacy/sources.yml"},
    )
    path = write_manifest(
        tmp_path, [STG_CUSTOMER], [CUSTOMER, package_source, excluded]
    )

    domain, _ = parse_dbt(DbtSource(path=path, exclude_folders=["models/legacy"]))

    assert set(tables(domain)) == {"crm.customer"}


def test_a_source_only_a_prejoin_reads_gets_no_stage(tmp_path):
    stage = model(
        "stg__crm__customer",
        dv(
            "stage",
            """
            source_model:
                crm: customer
            ldts: LOAD_TS
            rsrc: '!crm'
            prejoined_columns:
                COUNTRY_NAME:
                    src_name: geo
                    src_table: country
                    bk: NAME
                    this_column_name: COUNTRY
                    ref_column_name: CODE
            """,
        ),
        folder="models/staging",
    )
    path = write_manifest(tmp_path, [stage], [CUSTOMER, COUNTRY])

    domain, _ = map_manifest(path)

    found = tables(domain)
    assert found["geo.country"].generate_stage is False
    assert found["crm.customer"].generate_stage is True


def test_the_project_stores_the_tables_and_the_lineage(tmp_path):
    from engine.models import Project, SourceTable

    project = Project.objects.create(name="shop")
    path = write_manifest(
        tmp_path,
        [STG_CUSTOMER, STG_ADDRESS, PREP_ADDRESS],
        [CUSTOMER, ADDRESS],
        parent_map={PREP_ADDRESS[0]: [ADDRESS[0]]},
    )

    report = import_shop(project, path)
    again = import_shop(project, path)

    assert report.status == "success", report.issues
    rows = {
        t.physical_table_name: t for t in SourceTable.objects.filter(project=project)
    }
    assert rows["address"].generate_stage is False
    assert rows["customer"].generate_stage is True
    prestage = rows["pstg__crm__address"]
    assert prestage.generate_stage is True
    assert [t.physical_table_name for t in prestage.reads.all()] == ["address"]
    assert [t.physical_table_name for t in rows["address"].read_by.all()] == [
        "pstg__crm__address"
    ]
    # Importing again changes nothing
    assert all(e.action in ("unchanged", "skip") for e in again.plan.entities)
