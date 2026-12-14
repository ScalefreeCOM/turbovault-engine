"""Setting values that are Jinja expressions (spec D47).

A model's ``config()`` may compute a value: ``post_hook=my_macro(x=false)``,
``schema=var('schema')``. Stored settings are JSON, so such a value is kept as
``{"__expression__": "<the expression as written>"}``. Generation writes the
text back unquoted, so dbt evaluates it as the original model did; a string
would be taken literally (a hook would run the macro's text as SQL).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

EXPRESSION_KEY = "__expression__"


def expression(text: str) -> dict[str, str]:
    """A stored value that generation writes as the Jinja expression *text*."""
    return {EXPRESSION_KEY: text}


def expression_text(value: Any) -> str | None:
    """The Jinja expression a stored value holds, or None for a plain value."""
    if (
        isinstance(value, Mapping)
        and len(value) == 1
        and isinstance(value.get(EXPRESSION_KEY), str)
    ):
        return str(value[EXPRESSION_KEY])
    return None
