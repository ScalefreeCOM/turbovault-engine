"""
Whether a dbt model file builds what TurboVault generates (spec D53).

Generating into a dbt project replaces its files with TurboVault's, which
write the same datavault4dbt call in TurboVault's format. With the setting
``keep_unchanged_files`` a file is kept where only its format differs: both
files render to one call of the same datavault4dbt macro, with the same
parameters once ``yaml_metadata`` is resolved and the macro's defaults are
applied, the same ``config()`` arguments, and no SQL of their own.
"""

from __future__ import annotations

import re
from typing import Any

from engine.services.imports.dbt.datavault4dbt import (
    BOOLEAN_DEFAULTS,
    flag,
    interpret,
    normalize_derived_columns,
    normalize_hashdiff,
    normalize_hashed_columns,
    normalize_payload,
    normalize_source_models,
)
from engine.services.imports.dbt.extract import ModelCapture, capture_model

# SQL comments: what a model may have besides its macro call
_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)


def same_model(existing: str, generated: str) -> bool:
    """Whether ``existing`` builds what ``generated`` does (see the module)."""
    first = _read(existing)
    second = _read(generated)
    return first is not None and first == second


def _read(raw_code: str) -> tuple[Any, ...] | None:
    """The model's call and config(), normalized; None where it has more."""
    if "is_incremental" in raw_code:
        return None  # SQL the sandbox doesn't render (it isn't incremental)
    capture: ModelCapture = capture_model(raw_code)
    if capture.error or _COMMENTS.sub("", capture.output).strip():
        return None
    if len(capture.package_calls) != 1:
        return None
    (call,) = capture.package_calls
    params = _shaped(call.macro, dict(interpret(call).params))
    for name, default in BOOLEAN_DEFAULTS.get(call.macro, {}).items():
        value = flag(params, call.macro, name)
        if value == default:
            params.pop(name, None)
        else:
            params[name] = value
    return (
        call.package,
        call.macro,
        _normalized(params),
        _normalized(capture.config),
        tuple(sorted(capture.unresolved)),
    )


def _source_defaults(macro: str, params: dict[str, Any]) -> dict[str, Any]:
    """What a source of ``source_models`` takes from the entity's parameters."""
    if macro == "hub":
        return {
            "hk_column": params.get("hashkey"),
            "bk_columns": params.get("business_keys"),
        }
    if macro == "ref_hub":
        return {"ref_keys": params.get("ref_keys")}
    if macro in ("link", "nh_link"):
        return {
            "fk_columns": params.get("foreign_hashkeys"),
            "link_hk": params.get("link_hashkey"),
            "payload": params.get("payload"),
        }
    return {}


def _shaped(macro: str, params: dict[str, Any]) -> dict[str, Any]:
    """The parameters datavault4dbt accepts in several notations, in one."""
    if params.get("custom_rsrc") == "":
        # A PIT's custom_rsrc applies where is_something(): '' is none
        del params["custom_rsrc"]
    if "source_models" in params:
        params["source_models"] = normalize_source_models(
            params["source_models"], _source_defaults(macro, params)
        )
    if "src_hashdiff" in params:
        params["src_hashdiff"] = list(normalize_hashdiff(params["src_hashdiff"]))
    for name in ("src_payload", "payload"):
        if name in params:
            params[name] = normalize_payload(params[name])
    if macro == "stage":
        if "hashed_columns" in params:
            params["hashed_columns"] = list(
                normalize_hashed_columns(params["hashed_columns"])
            )
        if "derived_columns" in params:
            params["derived_columns"] = normalize_derived_columns(
                params["derived_columns"]
            )
    return params


def _normalized(value: Any) -> Any:
    """One shape per value, as datavault4dbt reads it: a list of one item is
    the item, strings are stripped, empty values left out."""
    if isinstance(value, dict):
        return {
            str(key): _normalized(item)
            for key, item in value.items()
            if item is not None
        }
    if isinstance(value, list | tuple):
        items = [_normalized(item) for item in value]
        return items[0] if len(items) == 1 else items
    if isinstance(value, str):
        return value.strip()
    return value
