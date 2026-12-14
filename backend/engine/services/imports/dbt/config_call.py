"""The values a model's ``config()`` call computes (spec D47).

dbt's manifest records a model's settings in ``unrendered_config``. A value
the model computes in its ``config()`` call (``post_hook=my_macro(x=false)``,
``schema=var('schema')``) comes as the text of the call, Python-styled
(``my_macro(x=False)``), indistinguishable from a string. Written back as a
string, the hook would run the macro's text as SQL.

So the import reads the model's own ``config(...)`` call: an argument that
isn't a literal is kept as an expression (``engine.services.expressions``),
which generation writes back unquoted, as the model has it.
"""

from __future__ import annotations

import re
from typing import Any

from jinja2 import Environment, nodes
from jinja2.exceptions import TemplateSyntaxError

from engine.services.expressions import expression
from engine.services.generation.project_yml import settings_key

_CONFIG_CALL = re.compile(r"(?<![\w.])config\s*\(")
_ENVIRONMENT = Environment()


def config_expressions(raw_code: str | None) -> dict[str, Any]:
    """The settings a model's ``config()`` call computes, by settings key.

    A value that is partly literal (a list of hooks, some of them macro
    calls) keeps its literal items. Literal values aren't returned: dbt's
    record of them is exact.
    """
    found: dict[str, Any] = {}
    for match in _CONFIG_CALL.finditer(raw_code or ""):
        arguments = _call_arguments(raw_code or "", match.end())
        if arguments is None:
            continue
        for argument in _split(arguments):
            name, value = _keyword(argument)
            if name is None:
                continue
            computed = _computed(value)
            if computed is not None:
                found[settings_key(name)] = computed
    return found


def _call_arguments(code: str, start: int) -> str | None:
    """The text between the call's parentheses; *start* is after ``(``."""
    end = _closing(code, start, ")")
    return code[start:end] if end is not None else None


def _closing(code: str, start: int, closer: str) -> int | None:
    """The index of the bracket closing at depth 0 from *start*."""
    depth = 0
    quote: str | None = None
    index = start
    while index < len(code):
        char = code[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                return index if char == closer else None
            depth -= 1
        index += 1
    return None


def _split(text: str) -> list[str]:
    """*text* split at its top-level commas."""
    parts: list[str] = []
    depth = 0
    quote: str | None = None
    current: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            if char == "\\" and index + 1 < len(text):
                current.append(char)
                index += 1
                char = text[index]
            elif char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    if "".join(current).strip():
        parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def _keyword(argument: str) -> tuple[str | None, str]:
    """``name=value`` as (name, value); (None, argument) for a positional
    argument."""
    match = re.match(r"([A-Za-z_][\w-]*)\s*=(?!=)\s*(.*)\Z", argument, re.DOTALL)
    if not match:
        return None, argument
    return match.group(1), match.group(2).strip()


def _parse(text: str) -> nodes.Expr | None:
    try:
        template = _ENVIRONMENT.parse("{{ " + text + " }}")
    except TemplateSyntaxError:
        return None
    body = template.body
    if len(body) != 1 or not isinstance(body[0], nodes.Output):
        return None
    (node,) = body[0].nodes
    return node if isinstance(node, nodes.Expr) else None


def _literal(node: nodes.Node) -> bool:
    if isinstance(node, nodes.Const):
        return True
    if isinstance(node, nodes.List | nodes.Tuple):
        return all(_literal(item) for item in node.items)
    if isinstance(node, nodes.Dict):
        return all(_literal(pair.key) and _literal(pair.value) for pair in node.items)
    if isinstance(node, nodes.Neg | nodes.Pos):
        return _literal(node.node)
    return False


def _computed(text: str) -> Any | None:
    """The value of a ``config()`` argument, if it computes something; None
    for a literal (or text that doesn't parse)."""
    node = _parse(text)
    if node is None or _literal(node):
        return None
    if isinstance(node, nodes.List) and text.startswith("[") and text.endswith("]"):
        # Hooks: a list of SQL strings and macro calls
        items: list[Any] = []
        for item in _split(text[1:-1]):
            parsed = _parse(item)
            if parsed is not None and _literal(parsed):
                items.append(parsed.as_const())
            else:
                items.append(expression(item))
        return items
    return expression(text)
