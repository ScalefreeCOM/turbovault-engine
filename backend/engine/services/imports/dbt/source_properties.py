"""A dbt project's sources as it declares them (spec D48).

TurboVault writes the sources files of a project it generates. So that dbt
finds the imported project's sources as before, the import keeps of each dbt
source:

- its name as the project writes it (``dbt_source_name``), where TurboVault's
  lowercase name differs: ``source()`` calls name it that way;
- the file declaring it (``sources_file``), unless TurboVault wrote that file;
- each table's warehouse table (``identifier``);
- the further properties (``dbt_properties``): freshness, loaded_at_field,
  loaded_at_query, loader, meta, tags, quoting, external and other configs. A
  value every table of a source shares goes onto the source;
- the generic tests of its tables and their columns (``data_tests``).

The manifest records each table's properties merged with its source's (the
YAML files aren't among the artifacts), so a value is placed where it holds
for all. It is written where the project's dbt version reads it: from dbt
1.10 on, freshness, loaded_at_field, loaded_at_query, meta and tags are
configs (``config:``), before they are top-level properties. A test's
arguments go under ``arguments:`` where dbt expects them there.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import TYPE_CHECKING, Any

from engine.services.export.model_outputs import dbt_source_name

if TYPE_CHECKING:
    from engine.services.imports.domain import DSourceColumn, DSourceSystem

# Source properties that are configs from dbt 1.10 on
_CONFIGS = ("freshness", "loaded_at_field", "loaded_at_query", "meta", "tags")
# Source properties that stay top-level
_PROPERTIES = ("loader", "quoting", "external")
# Configs the manifest records that aren't the project's to declare again
_IGNORED_CONFIGS = frozenset({"enabled"})
# The source() call in a generic test's model argument
_SOURCE_CALL = re.compile(
    r"\bsource\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)"
)


def _version(text: str) -> tuple[int, int] | None:
    numbers = re.findall(r"\d+", text or "")[:2]
    if not numbers:
        return None
    return int(numbers[0]), int(numbers[1]) if len(numbers) > 1 else 0


def _clean(value: Any) -> Any:
    """``value`` without the empty entries dbt fills in (a freshness's
    ``error_after: {count: null, period: null}``, ``filter: null``)."""
    if isinstance(value, dict):
        cleaned = {key: _clean(item) for key, item in value.items()}
        return {key: item for key, item in cleaned.items() if not _empty(item)}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == {} or value == []


class SourcePropertiesMapping:
    """The dbt import's reading of the project's sources (part of _Mapper)."""

    # -- recording ------------------------------------------------------------

    def _note_source_node(
        self, system: DSourceSystem, identifier: str, node: dict[str, Any]
    ) -> None:
        """The dbt source table a source table was mapped from."""
        if not hasattr(self, "_source_nodes"):
            self._source_nodes: dict[str, dict[str, dict[str, Any]]] = {}
        self._source_nodes.setdefault(system.name, {}).setdefault(identifier, node)

    # -- placing --------------------------------------------------------------

    @property
    def _configs_nested(self) -> bool:
        """Whether the project's dbt reads freshness, loaded_at_*, meta and
        tags as configs (dbt 1.10 on, dbt Fusion, the dbt platform's
        release tracks)."""
        version = _version(self.artifacts.dbt_version)
        return version is not None and version >= (1, 10)

    @property
    def _arguments_flag(self) -> bool | None:
        """The project's ``require_generic_test_arguments_property`` flag."""
        flags = (self.artifacts.dbt_project or {}).get("flags")
        flag = (
            flags.get("require_generic_test_arguments_property")
            if isinstance(flags, dict)
            else None
        )
        return flag if isinstance(flag, bool) else None

    @property
    def _arguments_nested(self) -> bool:
        """Whether the project's dbt expects a generic test's arguments under
        ``arguments:`` (its flag, on by default from dbt 1.12). Top-level
        arguments work with every version."""
        flag = self._arguments_flag
        if flag is not None:
            return flag
        version = _version(self.artifacts.dbt_version)
        return version is not None and version >= (1, 12)

    def _placed(self, values: dict[str, Any]) -> dict[str, Any]:
        """Properties as the project's dbt version reads them."""
        nested = self._configs_nested
        properties: dict[str, Any] = {}
        config: dict[str, Any] = {}
        for key in sorted(values, key=_property_order):
            if key in _PROPERTIES or (key in _CONFIGS and not nested):
                properties[key] = values[key]
            else:
                config[key] = values[key]
        if config:
            properties["config"] = config
        return properties

    # -- reading --------------------------------------------------------------

    @staticmethod
    def _table_values(node: dict[str, Any]) -> dict[str, Any]:
        """A dbt source table's properties as the manifest records them,
        merged with its source's. The unrendered value where there is one
        (``{{ var(...) }}`` stays)."""
        unrendered = node.get("unrendered_config") or {}
        config = node.get("config") or {}
        values: dict[str, Any] = {}
        for key in _CONFIGS:
            value = unrendered.get(key)
            if _empty(value):
                value = node.get(key, config.get(key))
            values[key] = _clean(value)
        # The table's own meta: dbt merges its source's into it
        source_meta = _clean(node.get("source_meta")) or {}
        if isinstance(values["meta"], dict):
            values["meta"] = {
                key: value
                for key, value in values["meta"].items()
                if source_meta.get(key) != value
            }
        for key in _PROPERTIES:
            values[key] = _clean(node.get(key))
        for key, value in unrendered.items():
            if key not in values and key not in _IGNORED_CONFIGS:
                values[key] = _clean(value)
        return {key: value for key, value in values.items() if not _empty(value)}

    def _source_tests(self) -> dict[tuple[str, str], list[tuple[str | None, Any]]]:
        """The generic tests the project declares on its source tables: by
        (source, table), lowercased, each with its column (None: the
        table's)."""
        nested = self._arguments_nested
        root = self.artifacts.project_name
        found: dict[tuple[str, str], list[tuple[str | None, Any]]] = {}
        for node in self.artifacts.nodes.values():
            meta = node.get("test_metadata") or {}
            if (
                node.get("resource_type") != "test"
                or not meta.get("name")  # a singular test: the project's file
                or node.get("package_name") != root
            ):
                continue
            arguments = dict(meta.get("kwargs") or {})
            target = _SOURCE_CALL.search(str(arguments.pop("model", "") or ""))
            if target is None:
                continue
            column = node.get("column_name") or arguments.get("column_name")
            arguments.pop("column_name", None)
            name = str(meta["name"])
            if meta.get("namespace"):
                name = f"{meta['namespace']}.{name}"
            body: dict[str, Any] = {}
            if arguments:
                body.update({"arguments": arguments} if nested else arguments)
            config = {
                key: value
                for key, value in (node.get("unrendered_config") or {}).items()
                if not _empty(value)
            }
            if config:
                body["config"] = config
            if node.get("description"):
                body["description"] = node["description"]
            entry = {name: body} if body else name
            tested = (target.group(1).lower(), target.group(2).lower())
            found.setdefault(tested, []).append(
                (str(column) if column else None, entry)
            )
        return found

    # -- storing --------------------------------------------------------------

    def _finish_sources(self) -> None:
        """Store each dbt source's name, file, properties and tests on its
        source system and tables."""
        nodes_by_system: dict[str, dict[str, dict[str, Any]]] = getattr(
            self, "_source_nodes", {}
        )
        tests = self._source_tests()
        for system_name, nodes in nodes_by_system.items():
            system = self.domain.source_systems.get(system_name)
            if system is None or not nodes:
                continue
            first = next(iter(nodes.values()))
            written = str(first.get("source_name") or "")
            system.dbt_source_name = (
                written if written and written != dbt_source_name(system.name) else ""
            )
            system.sources_file = self._sources_file(nodes.values())

            values = {
                identifier: self._table_values(node)
                for identifier, node in nodes.items()
            }
            shared = _shared(values.values())
            on_source = dict(shared)
            source_meta = _clean(first.get("source_meta"))
            if source_meta:
                on_source["meta"] = {**source_meta, **shared.get("meta", {})}
            system.dbt_properties = self._placed(on_source)

            for identifier, node in nodes.items():
                table = system.tables.get(identifier)
                if table is None:
                    continue
                own = {
                    key: value
                    for key, value in values[identifier].items()
                    if key not in shared or shared[key] != value
                }
                table.dbt_properties = self._placed(own)
                warehouse = str(node.get("identifier") or "")
                table.warehouse_identifier = (
                    warehouse if warehouse and warehouse != table.physical_name else ""
                )
                table.data_tests = []
                for column in table.columns.values():
                    column.data_tests = []
                key = (written.lower(), str(node.get("name") or "").lower())
                for column_name, entry in tests.get(key, []):
                    column = _column(table.columns, column_name)
                    if column is not None:
                        column.data_tests.append(entry)
                    elif column_name:
                        # A column the table doesn't list: the test names it
                        name, body = (
                            (entry, {})
                            if isinstance(entry, str)
                            else next(iter(entry.items()))
                        )
                        table.data_tests.append(
                            {name: {"column_name": column_name, **body}}
                        )
                    else:
                        table.data_tests.append(entry)

    def _sources_file(self, nodes: Any) -> str:
        """The file declaring a dbt source (the one most of its tables are
        in), relative to the dbt project; empty when TurboVault wrote it."""
        files = Counter(
            str(node.get("original_file_path") or "").replace("\\", "/")
            for node in nodes
        )
        path = files.most_common(1)[0][0] if files else ""
        return "" if not path or self._written_by_turbovault(path) else path

    # -- project settings -------------------------------------------------------

    def _suggest_test_arguments(self) -> None:
        """``test_arguments: nested`` where the project's dbt expects a
        generic test's arguments under ``arguments:`` (the generated
        relationships tests' ``to`` and ``field``)."""
        if not self.artifacts.dbt_version and self._arguments_flag is None:
            return
        flag = self._arguments_flag
        self._suggest(
            "test_arguments",
            "nested" if self._arguments_nested else "top_level",
            self.config.test_arguments,
            origin=(
                f"the project sets require_generic_test_arguments_property: {flag}"
                if flag is not None
                else f"dbt {self.artifacts.dbt_version}"
            ),
        )

    def _suggest_source_columns(self) -> None:
        """``source_columns: described`` where most of the project's source
        tables list no columns: TurboVault would list all of them."""
        nodes = [
            node
            for system in getattr(self, "_source_nodes", {}).values()
            for node in system.values()
        ]
        if not nodes:
            return
        listing = sum(1 for node in nodes if node.get("columns"))
        value = "described" if listing * 2 < len(nodes) else "all"
        self._suggest(
            "source_columns",
            value,
            self.config.source_columns,
            origin=f"{listing} of {len(nodes)} source tables list their columns",
        )


def _property_order(key: str) -> tuple[int, str]:
    order = (*_PROPERTIES, *_CONFIGS)
    return (order.index(key), key) if key in order else (len(order), key)


def _shared(tables: Any) -> dict[str, Any]:
    """The values every table has alike."""
    tables = list(tables)
    if not tables:
        return {}
    shared: dict[str, Any] = {}
    for key, value in tables[0].items():
        if all(table.get(key) == value for table in tables[1:]):
            shared[key] = value
    return shared


def _column(
    columns: dict[str, DSourceColumn], name: str | None
) -> DSourceColumn | None:
    if not name:
        return None
    lowered = name.lower()
    return next(
        (column for column in columns.values() if column.name.lower() == lowered),
        None,
    )
