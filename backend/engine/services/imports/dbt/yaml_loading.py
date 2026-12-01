"""
YAML as dbt reads it.

dbt loads YAML with libyaml's safe loader (``CSafeLoader``) when PyYAML has
it, which PyYAML's wheels do on every common platform. That covers its own
files (``dbt_project.yml``, ``packages.yml``) and ``fromyaml``, which
datavault4dbt models use for their ``yaml_metadata``. libyaml accepts tabs
where PyYAML's pure-Python loader refuses them ("found character '\\t' that
cannot start any token"): at the end of a line, between a key and its value,
before a comment. A project dbt parsed must parse here too, so the import
reads YAML with the same loader. Both loaders are safe loaders: they build
plain values only.

Without libyaml, the pure-Python loader reads the text with whitespace at the
ends of lines removed, which covers the most common case (trailing tabs).
"""

from __future__ import annotations

import re
from typing import Any

import yaml

_LOADER: type = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_TRAILING_WHITESPACE = re.compile(r"[ \t]+$", re.MULTILINE)


def load_yaml(text: str) -> Any:
    """``text`` parsed as dbt parses YAML. Raises ``yaml.YAMLError``."""
    if _LOADER is yaml.SafeLoader:
        text = _TRAILING_WHITESPACE.sub("", text)
    return yaml.load(text, Loader=_LOADER)  # noqa: S506 - a safe loader
