"""
What the generated models' YAML files name, describe and test (spec D54-D56).

- **Column names** (D54): datavault4dbt names the columns it adds (load date,
  record source, load end date, ...) after the project's variables
  (``datavault4dbt.ldts_alias``, ...), else its defaults. The YAML templates
  take them from ``dv_columns`` so a model's YAML documents the columns its
  table has.
- **Default descriptions** (D55): with ``output.default_descriptions`` off, a
  model or column without a stored description gets no description line.
- **Tests** (D56): ``output.tests`` turns each test TurboVault writes on or off
  (``hash_key_not_null: false``, the names in ``config_schema.GeneratedTest``);
  tests left out are on, and ``generate_tests`` still turns all off.
  ``data_tests()`` gives a column the tests the project keeps.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from jinja2 import pass_context
from jinja2.runtime import Context


@dataclass(frozen=True)
class DatavaultColumns:
    """The names datavault4dbt gives the columns it adds to every model."""

    ldts: str = "ldts"
    rsrc: str = "rsrc"
    ledts: str = "ledts"
    sdts: str = "sdts"
    is_current: str = "IS_CURRENT"
    is_active: str = "is_active"
    stg: str = "stg"

    @classmethod
    def from_vars(cls, global_vars: Mapping[str, Any] | None) -> DatavaultColumns:
        """The names the project's variables give, else datavault4dbt's."""
        defaults = cls()
        return cls(
            **{
                name: datavault4dbt_var(global_vars, variable, getattr(defaults, name))
                for name, variable in _VARIABLES.items()
            }
        )


# DatavaultColumns field -> the datavault4dbt variable naming it
_VARIABLES = {
    "ldts": "ldts_alias",
    "rsrc": "rsrc_alias",
    "ledts": "ledts_alias",
    "sdts": "sdts_alias",
    "is_current": "is_current_col_alias",
    "is_active": "is_active_alias",
    "stg": "stg_alias",
}


def datavault4dbt_var(
    global_vars: Mapping[str, Any] | None, name: str, default: str
) -> str:
    """A datavault4dbt variable (``ldts_alias`` for ``datavault4dbt.ldts_alias``)
    as the project sets it: at the top of ``vars:``, else under the package's
    scope (``vars: {datavault4dbt: {...}}``). A value that isn't plain text
    (empty, a Jinja expression) gives *default*."""
    key = f"datavault4dbt.{name}"
    scopes: list[Any] = [global_vars or {}]
    scoped = (global_vars or {}).get("datavault4dbt")
    if isinstance(scoped, Mapping):
        scopes.append(scoped)
    for scope in scopes:
        value = scope.get(key)
        if isinstance(value, str) and value.strip() and "{{" not in value:
            return value.strip()
    return default


@pass_context
def data_tests(context: Context, column: str, *tests: Any) -> list[Any]:
    """The tests of a column of kind *column* (``hash_key``, ``foreign_key``,
    ...) that the project generates: of *tests* (``'unique'``,
    ``'not_null'``, a ``relationships_test()`` entry; ``None`` is skipped),
    those its ``output.tests`` doesn't turn off, none without
    ``generate_tests``. For ``yaml_block``."""
    if not context.get("generate_tests", True):
        return []
    settings = context.get("generated_tests") or {}
    kept = []
    for test in tests:
        if test is None:
            continue
        name = test if isinstance(test, str) else next(iter(test), "")
        if settings.get(f"{column}_{name}", True) is not False:
            kept.append(test)
    return kept
