"""A build of one entity's part of the project (GenerationOptions.build_selected_only).

A preview reads only the entity, what its models need and the stages and sources it
loads from (builder.scope_of), instead of the whole project. Its models come out as a
whole-project build renders them, and so do the issues about it: names are checked
against the whole project (ModelBuilder.whole_project_names).
"""

from __future__ import annotations

import pytest

from tests.test_generation.test_model_outputs import _get, build_project


@pytest.fixture
def project(django_setup, db):
    """The model outputs' project, with a Link and its Satellite, a pre-stage, and a
    Satellite without a parent (which no build exports)."""
    from engine.models import (
        Link,
        LinkHubReference,
        LinkHubSourceMapping,
        Satellite,
        SatelliteColumn,
        SourceColumn,
        SourceSystem,
        SourceTable,
    )
    from engine.services.staging_service import get_or_create_staging_column

    project = build_project()
    crm = SourceSystem.objects.get(project=project, name="CRM")

    def table(name: str, *columns: str, **fields) -> tuple[SourceTable, dict]:
        source_table = SourceTable.objects.create(
            project=project,
            source_system=crm,
            physical_table_name=name,
            load_date_value="LOAD_TS",
            **fields,
        )
        return source_table, {
            column: get_or_create_staging_column(
                SourceColumn.objects.create(
                    source_table=source_table,
                    source_column_physical_name=column,
                    source_column_datatype="VARCHAR",
                )
            )
            for column in columns
        }

    orders, columns = table("ORDERS", "O_ID", "O_CUSTOMER", "O_STATUS", "LOAD_TS")
    customer_h = _get("Hub", hub_physical_name="CUSTOMER_H")
    link = Link.objects.create(
        project=project,
        link_physical_name="ORDER_CUSTOMER_L",
        link_hashkey_name="hk_order_customer_l",
    )
    reference = LinkHubReference.objects.create(link=link, hub=customer_h, sort_order=1)
    LinkHubSourceMapping.objects.create(
        link_hub_reference=reference,
        standard_hub_column=customer_h.columns.get(),
        staging_column=columns["O_CUSTOMER"],
    )
    link_satellite = Satellite.objects.create(
        project=project,
        satellite_physical_name="ORDER_CUSTOMER_S",
        parent_link=link,
        source_table=orders,
    )
    SatelliteColumn.objects.create(
        satellite=link_satellite, staging_column=columns["O_STATUS"]
    )
    table("CUSTOMER_EXTRA", "E_ID", table_type=SourceTable.TableType.PRESTAGE)
    Satellite.objects.create(
        project=project, satellite_physical_name="ORPHAN_S", source_table=orders
    )
    return project


def _preview(project, refs, *, scoped: bool):
    from engine.services.generation import generate
    from engine.services.generation.types import (
        EntityRef,
        EntitySelection,
        GenerationOptions,
    )

    report = generate(
        project=project,
        output_type="dbt",
        options=GenerationOptions(
            dry_run=True,
            return_content=True,
            entity_selection=EntitySelection(
                only_entities=[EntityRef(type=t, name=n) for t, n in refs]
            ),
            build_selected_only=scoped,
        ),
    )
    # The entity's models, picked as Studio picks them: by the type they are of
    kinds = {t for t, _n in refs}
    files = sorted(
        (a.path, a.content)
        for a in report.artifacts
        if a.kind == "sql_model"
        and a.entity_type
        and any(a.entity_type == k or a.entity_type.startswith(f"{k}_") for k in kinds)
    )
    # The issues about the previewed entities, and those about no entity: a
    # whole-project build also renders, and warns about, the rest of the project.
    selected = set(refs)
    issues = sorted(
        (i.severity, i.code, i.message, str(i.entity))
        for i in report.issues
        if i.entity is None or (i.entity.type, i.entity.name) in selected
    )
    return report.status, files, issues


ENTITIES = [
    ("hub", "CUSTOMER_H"),
    ("hub", "NATION_RH"),
    ("link", "ORDER_CUSTOMER_L"),
    ("satellite", "CUSTOMER_S"),
    ("satellite", "ORDER_CUSTOMER_S"),
    ("satellite", "NATION_RS"),
    ("pit", "CUSTOMER_PIT"),
    ("reference_table", "NATION_R"),
]


@pytest.mark.parametrize("v1_views", [True, False])
def test_the_whole_projects_names_are_a_full_exports(project, v1_views):
    from engine.services.export.builder import ModelBuilder
    from engine.services.generation.name_validation import _entity_names
    from engine.services.generation.validators import _project_models

    builder = ModelBuilder(project)
    export = builder.build()
    names = builder.whole_project_names(v1_views)

    assert names.models == _project_models(export, v1_views)
    assert names.entities == _entity_names(export)
    assert ("satellite", "ORPHAN_S") not in names.entities
    assert any(kind == "prestage" for kind, *_rest in names.models)


def test_an_entitys_part_holds_what_its_models_need(project):
    from engine.services.export.builder import ModelBuilder, scope_of

    scope = scope_of(project, [("pit", "CUSTOMER_PIT")])
    export = ModelBuilder(project).build(scope=scope)

    assert [pit.pit_name for pit in export.pits] == ["CUSTOMER_PIT"]
    assert [hub.hub_name for hub in export.hubs] == ["CUSTOMER_H"]
    assert [sat.satellite_name for sat in export.satellites] == ["CUSTOMER_S"]
    assert export.links == [] and export.reference_tables == []
    assert [stage.source_table for stage in export.stages] == ["CUSTOMER"]
    assert [t.table_name for s in export.sources for t in s.tables] == ["CUSTOMER"]


def test_a_link_satellites_part_holds_its_link_and_the_links_hubs(project):
    from engine.services.export.builder import ModelBuilder, scope_of

    scope = scope_of(project, [("satellite", "ORDER_CUSTOMER_S")])
    export = ModelBuilder(project).build(scope=scope)

    assert [link.link_name for link in export.links] == ["ORDER_CUSTOMER_L"]
    assert [hub.hub_name for hub in export.hubs] == ["CUSTOMER_H"]
    assert sorted(stage.source_table for stage in export.stages) == [
        "CUSTOMER",
        "ORDERS",
    ]


def test_a_source_table_selection_builds_the_whole_project(project):
    from engine.services.export.builder import scope_of

    assert scope_of(project, [("source_table", "CUSTOMER")]) is None


@pytest.mark.parametrize("refs", [[ref] for ref in ENTITIES])
def test_each_entitys_preview_is_the_same_built_from_its_part(project, refs):
    full = _preview(project, refs, scoped=False)

    assert _preview(project, refs, scoped=True) == full
    assert full[1], "the preview renders the entity"


def test_names_still_clash_with_entities_outside_the_part(project):
    from engine.models import Hub

    # Differs only in case from CUSTOMER_H; and a Hub named as NATION_RS's v1 view
    Hub.objects.create(project=project, hub_physical_name="customer_h")
    Hub.objects.create(project=project, hub_physical_name="NATION_RS_v1")

    for refs, code in (
        ([("hub", "CUSTOMER_H")], "validate.name.case_collision"),
        ([("satellite", "NATION_RS")], "validate.model.duplicate_name"),
    ):
        full = _preview(project, refs, scoped=False)
        scoped = _preview(project, refs, scoped=True)
        assert code in {issue[1] for issue in scoped[2]}
        assert scoped[0] == full[0]
        on_entity = [issue for issue in full[2] if refs[0][1] in issue[3]]
        assert [issue for issue in scoped[2] if refs[0][1] in issue[3]] == on_entity
