"""A Link's or Satellite's hash key named other than its Hub's (spec D51).

A relationships test on the column is the project's own word: it wins over a
hash key name that is another Hub's, unless the stage hashes another number
of columns into the column than the tested Hub has business keys. Satellites
read the tests too. Both cases are warned about: the project contradicts
itself. Where nothing decides, the error guesses from the stages (a hint).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.imports.dbt.test_dbt_mapping import (
    CUSTOMER,
    CUSTOMER_H,
    CUSTOMER_S_V0,
    ORDER_H,
    ORDERS,
    STG_CUSTOMER,
    STG_ORDERS,
    codes,
    dv,
    map_manifest,
    model,
    relationship,
    write_manifest,
)

pytestmark = pytest.mark.django_db


def _with_hashes(stage: tuple, lines: str) -> tuple:
    """The stage with more hashed columns (YAML lines under hashed_columns)."""
    unique_id, node = stage
    return model(
        node["name"],
        node["raw_code"].replace("hashed_columns:\n", "hashed_columns:\n" + lines),
        folder="models/staging",
    )


# account_h has two business keys; the orders stage hashes one customer
# number into hk_account_h, as customer_h's key.
STG_CUSTOMER_ACCOUNTS = _with_hashes(
    STG_CUSTOMER, "    hk_account_h:\n        - ID\n        - COUNTRY\n"
)
STG_ORDERS_ACCOUNTS = _with_hashes(
    STG_ORDERS,
    "    hk_account_h:\n        - CUSTOMER_ID\n"
    "    hd_order_s:\n        is_hashdiff: true\n        columns:\n"
    "            - AMOUNT\n",
)
ACCOUNT_H = model(
    "account_h",
    dv(
        "hub",
        """
        hashkey: hk_account_h
        business_keys: [ID, COUNTRY]
        source_models: stg__crm__customer
        """,
    ),
)
ORDER_ACCOUNT_L = model(
    "order_account_l",
    dv(
        "link",
        """
        link_hashkey: hk_order_customer_l
        foreign_hashkeys:
            - hk_order_h
            - hk_account_h
        source_models: stg__crm__orders
        """,
    ),
)
ORDER_S = model(
    "order_s_v0",
    dv(
        "sat_v0",
        """
        source_model: stg__crm__orders
        parent_hashkey: hk_account_h
        src_hashdiff: hd_order_s
        src_payload: [AMOUNT]
        """,
    ),
)


def _accounts(tmp_path: Path, *extra) -> Path:
    return write_manifest(
        tmp_path,
        [STG_CUSTOMER_ACCOUNTS, STG_ORDERS_ACCOUNTS, CUSTOMER_H, ORDER_H, ACCOUNT_H]
        + list(extra),
        [CUSTOMER, ORDERS],
    )


def _hubs_of(link) -> list[tuple[str, str]]:
    return [
        (r.hub_physical_name, r.hub_hashkey_alias_in_link) for r in link.hub_references
    ]


def _contradictions(issues) -> list:
    return [i for i in issues if i.code == "dbt.relationships_test_contradicts"]


def test_a_test_naming_another_hub_wins_over_the_hash_key_name(tmp_path):
    test = relationship("order_account_l", "hk_account_h", "customer_h")

    domain, issues = map_manifest(_accounts(tmp_path, ORDER_ACCOUNT_L, test))

    assert _hubs_of(domain.links["order_account_l"]) == [
        ("order_h", ""),
        ("customer_h", "hk_account_h"),
    ]
    (warning,) = _contradictions(issues)
    assert warning.severity == "warning"
    assert (
        "'hk_account_h' is the hash key name of 'account_h', but its relationships "
        "test references 'customer_h': taken as 'customer_h''s"
    ) in warning.message
    assert "dbt.hash_inputs_differ" not in codes(issues)


def test_the_stages_width_can_overrule_the_test(tmp_path):
    """customer_h's key from one column: a test naming account_h (two keys)
    must be wrong."""
    link = model(
        "order_customer_l",
        dv(
            "link",
            """
            link_hashkey: hk_order_customer_l
            foreign_hashkeys: [hk_order_h, hk_customer_h]
            source_models: stg__crm__orders
            """,
        ),
    )
    test = relationship("order_customer_l", "hk_customer_h", "account_h")

    domain, issues = map_manifest(_accounts(tmp_path, link, test))

    assert _hubs_of(domain.links["order_customer_l"]) == [
        ("order_h", ""),
        ("customer_h", ""),
    ]
    (warning,) = _contradictions(issues)
    assert (
        "the stage hashes 1 column into it and 'account_h' has 2 business keys, "
        "so it is taken as 'customer_h''s"
    ) in warning.message


def test_a_satellite_reads_its_relationships_test(tmp_path):
    test = relationship("order_s_v0", "hk_account_h", "customer_h")

    domain, issues = map_manifest(_accounts(tmp_path, ORDER_S, test))

    satellite = domain.satellites["order_s"]
    assert (satellite.parent_entity_name, satellite.parent_entity_type) == (
        "customer_h",
        "hub",
    )
    (warning,) = _contradictions(issues)
    assert "Satellite 'order_s_v0':" in warning.message


def test_a_satellite_on_a_key_no_hub_has_follows_its_test(tmp_path):
    stage = _with_hashes(STG_CUSTOMER, "    hk_client_h:\n        - ID\n")
    satellite = model(
        "client_s_v0",
        CUSTOMER_S_V0[1]["raw_code"].replace(
            "parent_hashkey: hk_customer_h", "parent_hashkey: hk_client_h"
        ),
    )
    test = relationship("client_s_v0", "hk_client_h", "customer_h")
    path = write_manifest(
        tmp_path, [stage, STG_ORDERS, CUSTOMER_H, satellite, test], [CUSTOMER, ORDERS]
    )

    domain, issues = map_manifest(path)

    assert domain.satellites["client_s"].parent_entity_name == "customer_h"
    (warning,) = _contradictions(issues)
    assert "no imported Hub or Link has 'hk_client_h'" in warning.message
    assert "dbt.reference_unresolved" not in codes(issues)


def test_without_a_test_the_error_guesses_from_the_stages(tmp_path):
    """hk_seller_h hashes what another stage column hashes into
    order_line_h's own key."""
    stage = _with_hashes(
        STG_ORDERS,
        "    hk_order_line_h:\n        - ORDER_ID\n        - LINE_NO\n"
        "    hk_seller_h:\n        - ORDER_ID\n        - LINE_NO\n",
    )
    order_line_h = model(
        "order_line_h",
        dv(
            "hub",
            """
            hashkey: hk_order_line_h
            business_keys: [ORDER_ID, LINE_NO]
            source_models: stg__crm__orders
            """,
        ),
    )
    link = model(
        "order_seller_l",
        dv(
            "link",
            """
            link_hashkey: hk_order_customer_l
            foreign_hashkeys: [hk_order_h, hk_seller_h]
            source_models: stg__crm__orders
            """,
        ),
    )
    path = write_manifest(
        tmp_path,
        [STG_CUSTOMER, stage, CUSTOMER_H, ORDER_H, order_line_h, link],
        [CUSTOMER, ORDERS],
    )

    domain, issues = map_manifest(path)

    assert "order_seller_l" not in domain.links
    (error,) = [i for i in issues if i.code == "dbt.link_hub_ambiguous"]
    assert error.message.endswith(
        "; the link is left out. Probably 'order_line_h': the stage "
        "'stg__crm__orders' hashes the same columns into 'hk_order_line_h'"
    )


def test_the_tested_hub_loads_from_the_satellites_stage_under_its_column(tmp_path):
    """order_h doesn't load from the customer stage: it does now, its key as
    the stage hashes hk_buyer_h."""
    stage = _with_hashes(STG_CUSTOMER, "    hk_buyer_h:\n        - ID\n")
    satellite = model(
        "buyer_s_v0",
        CUSTOMER_S_V0[1]["raw_code"].replace(
            "parent_hashkey: hk_customer_h", "parent_hashkey: hk_buyer_h"
        ),
    )
    test = relationship("buyer_s_v0", "hk_buyer_h", "order_h")
    path = write_manifest(
        tmp_path, [stage, STG_ORDERS, ORDER_H, satellite, test], [CUSTOMER, ORDERS]
    )

    domain, issues = map_manifest(path)

    assert domain.satellites["buyer_s"].parent_entity_name == "order_h"
    (warning,) = _contradictions(issues)
    assert warning.message.endswith(
        "TurboVault generates the satellite with 'hk_order_h' in its place"
    )
    assert "dbt.hub_source_added" in codes(issues)
    (key,) = domain.hubs["order_h"].columns
    assert ("crm|customer", "ID") in {
        (m.source_table_identifier, m.source_column_name) for m in key.source_mappings
    }
