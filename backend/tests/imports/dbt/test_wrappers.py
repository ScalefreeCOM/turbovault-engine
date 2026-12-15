"""Project macros: which ones the import renders, and how it reports the rest
(spec D50).

A project macro is a wrapper when it reaches a Data Vault entity macro:
directly, or through other project macros. One calling only datavault4dbt's
helpers (``is_list``, ``escape_column_names``) builds no entity, so a model
calling it isn't rendered. Models no import reads get one warning per project
macro: the project's own version of a datavault4dbt macro wherever it's
called, another macro among the Data Vault models.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.imports.dbt.test_dbt_mapping import (
    CUSTOMER,
    ORDERS,
    STG_CUSTOMER,
    STG_ORDERS,
    codes,
    map_manifest,
    model,
    write_manifest,
)

pytestmark = pytest.mark.django_db

# A source mart: lists the columns of a relation (helpers only)
MART_COLUMNS = (
    "mart_columns",
    "{% macro mart_columns(relation) %}"
    "{% for column in adapter.get_columns_in_relation(relation) %}"
    "{{ datavault4dbt.escape_column_names(column.name) }}"
    "{% endfor %}{% endmacro %}",
)
DV_HUB = (
    "dv_hub",
    "{% macro dv_hub(hashkey, keys, source) %}"
    "{{ datavault4dbt.hub(hashkey=hashkey, business_keys=keys, "
    "source_models=source) }}{% endmacro %}",
)
# Reaches datavault4dbt.hub through dv_hub
CUSTOMER_HUB = (
    "customer_hub",
    "{% macro customer_hub() %}"
    "{{ dv_hub('hk_customer_h', ['ID'], 'stg__crm__customer') }}{% endmacro %}",
)
# The project's own eff_sat_v0: SQL of its own, helpers only
OWN_EFF_SAT = (
    "eff_sat_v0",
    "{% macro eff_sat_v0(source_model, tracked_hashkey) %}"
    "{%- if datavault4dbt.is_list(tracked_hashkey) %}{% endif -%}"
    "select * from {{ ref(source_model) }}{% endmacro %}",
)


def _manifest(tmp_path: Path, nodes: list, *macros: tuple[str, str]) -> Path:
    path = write_manifest(
        tmp_path, [STG_CUSTOMER, STG_ORDERS, *nodes], [CUSTOMER, ORDERS]
    )
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["macros"] = {
        f"macro.shop.{name}": {
            "name": name,
            "package_name": "shop",
            "original_file_path": f"macros/{name}.sql",
            "macro_sql": sql,
        }
        for name, sql in macros
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def _warnings(issues) -> list:
    return [i for i in issues if i.code == "dbt.entity_not_datavault4dbt"]


def test_a_macro_calling_only_helpers_isnt_rendered(tmp_path):
    """It would fail on adapter.get_columns_in_relation, which the import
    can't answer."""
    mart = model(
        "customer_mart",
        "select {{ mart_columns(ref('stg__crm__customer')) }}",
        folder="models/marts",
    )

    _domain, issues = map_manifest(_manifest(tmp_path, [mart], MART_COLUMNS))

    assert "dbt.model_render_failed" not in codes(issues)
    (info,) = [i for i in issues if i.code == "dbt.model_not_mapped"]
    assert info.location.node_id == "model.shop.customer_mart"


def test_a_wrapper_reached_through_another_macro_is_rendered(tmp_path):
    hub = model("customer_h", "{{ customer_hub() }}")

    domain, issues = map_manifest(_manifest(tmp_path, [hub], DV_HUB, CUSTOMER_HUB))

    (key,) = domain.hubs["customer_h"].columns
    assert key.name == "ID"
    assert "dbt.model_render_failed" not in codes(issues)


def test_models_among_the_data_vault_get_one_warning_per_macro(tmp_path):
    views = [
        model(name, "select {{ mart_columns(ref('customer_h')) }}")
        for name in ("customer_s_v2", "order_s_v2")
    ]
    hub = model("customer_h", "{{ customer_hub() }}")

    _domain, issues = map_manifest(
        _manifest(tmp_path, [hub, *views], MART_COLUMNS, DV_HUB, CUSTOMER_HUB)
    )

    (warning,) = _warnings(issues)
    assert warning.severity == "warning"
    assert warning.location.file == "macros/mart_columns.sql"
    assert warning.message == (
        "2 models among the Data Vault models call the project macro "
        "mart_columns(), which calls no datavault4dbt entity macro: they aren't "
        "imported and stay in the dbt project (customer_s_v2, order_s_v2)"
    )


def test_the_projects_own_version_of_a_datavault4dbt_macro_is_named(tmp_path):
    effectivity = model(
        "customer_es",
        "{{ eff_sat_v0(source_model='stg__crm__customer', "
        "tracked_hashkey='hk_customer_h') }}",
        folder="models/marts",
    )

    _domain, issues = map_manifest(_manifest(tmp_path, [effectivity], OWN_EFF_SAT))

    (warning,) = _warnings(issues)
    assert warning.message.startswith(
        "1 model calls the project's own eff_sat_v0(), named like datavault4dbt's "
        "macro: the import reads datavault4dbt's macros only, so it isn't "
        "imported and stays in the dbt project (customer_es)"
    )
    assert "dispatch implementation (<adapter>__eff_sat_v0)" in warning.suggestion


def test_naming_the_package_in_a_var_doesnt_render_a_model(tmp_path):
    mart = model(
        "customer_mart",
        'select \'{{ var("datavault4dbt.unknown_value__STRING", "?") }}\' as c, '
        "{{ adapter.get_columns_in_relation(ref('stg__crm__customer')) | length }}",
        folder="models/marts",
    )

    _domain, issues = map_manifest(_manifest(tmp_path, [mart]))

    assert "dbt.model_render_failed" not in codes(issues)


def test_a_model_failing_after_a_helper_call_is_reported(tmp_path):
    mart = model(
        "customer_mart",
        "{%- if datavault4dbt.is_list(['ID']) %}{% endif -%}"
        "{% for column in adapter.get_columns_in_relation(ref('customer_h')) %}"
        "{{ column }}{% endfor %}",
        folder="models/marts",
    )

    _domain, issues = map_manifest(_manifest(tmp_path, [mart]))

    (error,) = [i for i in issues if i.code == "dbt.model_render_failed"]
    assert error.location.node_id == "model.shop.customer_mart"
