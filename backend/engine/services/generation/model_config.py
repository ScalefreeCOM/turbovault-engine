"""
The ``config()`` block of a generated dbt model.

SQL templates write it with ``[[ model_config(materialized=..., tags=[...]) ]]``
and YAML templates write the model's tags with ``[[ model_tags([...]) ]]``.
The arguments are the template's defaults; a model's stored settings (see
``engine.models.ModelOutput``) override them: materialization, alias, schema,
database, plus further ``config()`` keys added as they are. Stored tags add to
the template's tags, which the project setting ``add_default_tags`` turns off
(spec D26).

``dbt_project.yml`` sets each layer's schema and materialization for the
layer's folder only. A model stored in a folder outside its layer's folder
therefore gets them in its own ``config()``, unless its settings say
otherwise.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from markupsafe import Markup

from engine.services.export.models import ModelOutputDef
from engine.services.expressions import expression_text

# Keys the block writes first, in this order; the rest follow as given.
_LEADING_KEYS = ("materialized", "alias", "schema", "database", "tags")


@dataclass(frozen=True)
class LayerDefaults:
    """Schema and materialization of the layer a model belongs to."""

    materialized: str | None
    schema: str | None


@dataclass(frozen=True)
class KeptFolderMaterialization:
    """What an existing dbt project's kept ``dbt_project.yml`` gives a model's
    folder, where its settings apply instead of the layer's (spec D57)."""

    # The model's layer (staging, raw_vault, business_vault, control)
    layer: str
    # The folders' +materialized; None: none sets one (dbt builds a view)
    materialized: Any
    # The folder that sets it, else the model's folder
    folder: str


def jinja_literal(value: Any) -> str:
    """*value* as a literal of dbt's Jinja, for a ``config()`` argument.

    Strings take single quotes, or double quotes when they contain single
    quotes but no double quotes (``"{{ macro('x') }}"`` reads best that way).
    A stored expression (``engine.services.expressions``) is written as it
    is: dbt evaluates it.
    """
    if (text := expression_text(value)) is not None:
        return text
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "none"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        # A plain str: under autoescape a template's concatenated value is
        # Markup, whose replace() would HTML-escape the escapes added below
        value = str.__str__(value)
        if "'" in value and '"' not in value and "\\" not in value:
            return f'"{value}"'
        escaped = value.replace("\\", "\\\\").replace("'", "\\'")
        return f"'{escaped}'"
    if isinstance(value, Mapping):
        items = ", ".join(
            f"{jinja_literal(str(k))}: {jinja_literal(v)}" for k, v in value.items()
        )
        return "{" + items + "}"
    if isinstance(value, Sequence):
        return "[" + ", ".join(jinja_literal(item) for item in value) + "]"
    return jinja_literal(str(value))


def yaml_tags_literal(tags: Sequence[str]) -> str:
    """Tags as a YAML flow sequence of single-quoted strings."""
    return "[" + ", ".join("'" + tag.replace("'", "''") + "'" for tag in tags) + "]"


def config_block(settings: Mapping[str, Any]) -> str:
    """A ``{{ config(...) }}`` call with one argument per line; nothing
    without settings (dbt rejects an empty ``config()``)."""
    if not settings:
        return ""
    lines = [f"    {key}={jinja_literal(value)}" for key, value in settings.items()]
    return "{{ config(\n" + ",\n".join(lines) + "\n) }}"


def _clean_tags(tags: Sequence[Any] | None) -> list[str]:
    """Template default tags without the empty ones (e.g. a model without group)."""
    return [str(tag) for tag in tags or [] if tag]


class ModelConfig:
    """The ``config()`` settings of one model, for its templates.

    Called from a SQL template, it renders the ``config()`` block; ``tags``
    renders the tags of the YAML file. ``config_used`` and ``tags_used``
    record whether the templates did: a workspace's copy of a template from
    before stored settings existed doesn't, and generation warns.
    """

    def __init__(
        self,
        output: ModelOutputDef | None = None,
        layer: LayerDefaults | None = None,
        *,
        default_tags: bool = True,
        inherited: Any = None,
        kept_folder: KeptFolderMaterialization | None = None,
    ) -> None:
        self.output = output
        self.layer = layer
        # Set where a kept dbt_project.yml's folder decides the materialization
        self.kept_folder = kept_folder
        # Settings the model's original folder gave it, which its folder in
        # TurboVault's structure doesn't (project_yml.Settings): the model
        # keeps them in its config(), below its template's and its own
        self.inherited = inherited
        # Whether the template's own tags are written (add_default_tags)
        self.default_tags = default_tags
        self.config_used = False
        self.tags_used = False
        # The materialization the rendered config() block sets, if any
        self.materialized: Any = None

    @property
    def needs_config(self) -> bool:
        """Whether the SQL needs more than an old template's ``config()``."""
        return (
            bool(self.layer)
            or not self.default_tags
            or bool(self.inherited and (self.inherited.values or self.inherited.tags))
            or bool(self.output and self.output.settings())
        )

    @property
    def needs_tags(self) -> bool:
        """Whether the YAML needs other tags than an old template's defaults."""
        return not self.default_tags or bool(self.output and self.output.tags)

    def _tags(self, defaults: Sequence[Any] | None) -> list[str]:
        """The template's tags (unless turned off), then the stored ones and
        the ones its original folder gave it."""
        tags = _clean_tags(defaults) if self.default_tags else []
        stored = self.output.tags if self.output else None
        inherited = self.inherited.tags if self.inherited else []
        for tag in [*(stored or []), *inherited]:
            if tag not in tags:
                tags.append(tag)
        return tags

    def settings(self, **defaults: Any) -> dict[str, Any]:
        """The model's ``config()`` settings: stored over template defaults."""
        stored = self.output.settings() if self.output else {}
        layer = self.layer or LayerDefaults(None, None)
        inherited = dict(self.inherited.values) if self.inherited else {}

        # Stored over the template's defaults over the original folder's over
        # the layer's
        leading: dict[str, Any] = {
            "materialized": stored.get("materialized")
            or defaults.get("materialized")
            or inherited.get("materialized")
            or layer.materialized,
            "alias": stored.get("alias")
            or defaults.get("alias")
            or inherited.get("alias"),
            "schema": stored.get("schema")
            or defaults.get("schema")
            or inherited.get("schema")
            or layer.schema,
            "database": stored.get("database")
            or defaults.get("database")
            or inherited.get("database"),
        }
        for key in ("materialized", "alias", "schema", "database"):
            inherited.pop(key, None)
        result = {key: value for key, value in leading.items() if value}
        tags = self._tags(defaults.get("tags"))
        if tags:
            result["tags"] = tags

        for key, value in inherited.items():
            result[key] = value
        for key, value in defaults.items():
            if key not in _LEADING_KEYS and value is not None:
                result[key] = value
        for key, value in stored.items():
            if key in _LEADING_KEYS:
                continue
            if value == [] and defaults.get(key) is not None:
                # Stored empty in place of the template's default (a PIT
                # without the clean-up hook): left out (spec D52)
                result.pop(key, None)
            else:
                result[key] = value
        return result

    def __call__(self, **defaults: Any) -> Markup:
        self.config_used = True
        settings = self.settings(**defaults)
        self.materialized = settings.get("materialized")
        return Markup(config_block(settings))

    def tags(self, defaults: Sequence[Any] | None = None) -> Markup:
        """The model's tags as a YAML flow sequence: the template's (unless
        turned off) and the stored ones."""
        self.tags_used = True
        return Markup(yaml_tags_literal(self._tags(defaults)))

    def context(self) -> dict[str, Any]:
        """Template variables: ``model_config`` and ``model_tags``."""
        return {"model_config": self, "model_tags": self.tags}
