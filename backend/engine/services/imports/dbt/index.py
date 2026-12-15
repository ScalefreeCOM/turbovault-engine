"""
The models of a dbt project, with the datavault4dbt call each one makes.

Every model of the root project is rendered once in the sandbox
(``extract.capture_model``). A model whose first Data Vault macro call is one
the import knows (``datavault4dbt.SIGNATURES``) becomes a ``DbtModel`` with
that call interpreted (``datavault4dbt.interpret``); the mapping works from
these. Models without a call are kept too: a stage may read them (pre-stages),
and the report lists the ones nothing maps.

Models the import leaves out (``left_out``) get no call: those in a folder the
caller excludes, and the Business Vault's. A Business Vault builds business
Hubs, Links and Satellites with the same macros as the Raw Vault, so models
in a folder named like one (``business_vault``, ``bv``, ``bdv``,
``40_business_vault``, ...) are left out, except the kinds TurboVault keeps
there itself: PITs, reference tables and snapshot controls.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from engine.services.imports.dbt.artifacts import DbtArtifacts
from engine.services.imports.dbt.datavault4dbt import (
    ENTITY_MACROS,
    DvCall,
    interpret,
)
from engine.services.imports.dbt.extract import (
    CAPTURED_PACKAGES,
    ModelCapture,
    capture_model,
)
from engine.services.imports.errors import Code, make_issue
from engine.services.imports.types import Issue, IssueLocation

# Data Vault macros of datavault4dbt the import doesn't map.
UNSUPPORTED_MACROS = frozenset({"xts"})

# Resource types a stage can read with ref().
_REFERABLE = frozenset({"model", "seed", "snapshot"})

_MACRO_DEFINITION = re.compile(r"\s*\{%-?\s*macro\b")

# A relationships test's model: ``ref('customer_h')``, ``ref('pkg', 'x')``
_REF_CALL = re.compile(r"ref\(\s*(?:['\"][^'\"]+['\"]\s*,\s*)?['\"]([^'\"]+)['\"]")
# dbt's relationships test, and dbt_utils' variant with a condition
_RELATIONSHIPS_TESTS = frozenset({"relationships", "relationships_where"})

# Folder names of a Business Vault, after a leading number ("40_") is removed.
_BUSINESS_VAULT_FOLDERS = frozenset(
    {
        "business_vault",
        "businessvault",
        "business_data_vault",
        "businessdatavault",
        "bv",
        "bdv",
    }
)

# What a Business Vault holds that TurboVault models itself: imported from it.
BUSINESS_VAULT_KEPT = frozenset(
    {"pit", "ref_table", "control_snap_v0", "control_snap_v1"}
)


def business_vault_folder(path: str) -> str | None:
    """The Business Vault folder a model's file sits in, if any:
    ``models/40_business_vault/hubs/x.sql`` -> ``models/40_business_vault``."""
    parts = PurePosixPath(path).parent.parts
    for position, part in enumerate(parts):
        name = re.sub(r"^\d+[_\- ]*", "", part.strip().lower())
        name = name.replace("-", "_").replace(" ", "_")
        if name in _BUSINESS_VAULT_FOLDERS or name.endswith("_business_vault"):
            return PurePosixPath(*parts[: position + 1]).as_posix()
    return None


def _normalized_folder(folder: str) -> str:
    return (
        PurePosixPath(folder.strip().replace("\\", "/").strip("/")).as_posix().lower()
    )


# A call of a package macro: ``datavault4dbt.hub(``, ``automate_dv.hub (``
_PACKAGE_CALL = re.compile(
    r"\b(" + "|".join(map(re.escape, CAPTURED_PACKAGES)) + r")\s*\.\s*(\w+)\s*\("
)


def _calls_package(sql: str) -> bool:
    """Whether the code calls a macro of a Data Vault package.

    A ``var('datavault4dbt.ldts_alias')`` names a package but calls nothing.
    """
    return _PACKAGE_CALL.search(sql) is not None


def _calls_entity_macro(sql: str) -> bool:
    """Whether the code calls a Data Vault macro the import reads or reports.

    datavault4dbt's entity macros (and the ones it doesn't map), and any macro
    of the other packages. datavault4dbt's helpers (``is_list``,
    ``escape_column_names``, ...) build no entity (spec D50).
    """
    return any(
        package != "datavault4dbt"
        or macro in ENTITY_MACROS
        or macro in UNSUPPORTED_MACROS
        for package, macro in _PACKAGE_CALL.findall(sql)
    )


def _calls_macro(sql: str, name: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(name)}\s*\(", sql) is not None


def _wrapper_macros(macros: dict[str, str]) -> dict[str, str]:
    """The project's macros that reach a Data Vault entity macro (wrappers).

    Directly, or through other project macros (spec D50). A macro that only
    calls datavault4dbt's helpers is no wrapper: a model calling it builds no
    entity, so it isn't rendered. Only macro definitions: generic tests,
    materializations and docs blocks aren't loaded into the sandbox.
    """
    definitions = {
        name: sql for name, sql in macros.items() if _MACRO_DEFINITION.match(sql)
    }
    wrappers = {name for name, sql in definitions.items() if _calls_entity_macro(sql)}
    while True:
        more = {
            name
            for name, sql in definitions.items()
            if name not in wrappers
            and any(_calls_macro(sql, wrapper) for wrapper in wrappers)
        }
        if not more:
            break
        wrappers |= more
    return {name: definitions[name] for name in sorted(wrappers)}


def _called_wrappers(code: str, wrappers: dict[str, str]) -> dict[str, str]:
    """The wrappers the code calls, with the wrappers those call."""
    called: dict[str, str] = {}
    pending = [code]
    while pending:
        text = pending.pop()
        for name, sql in wrappers.items():
            if name not in called and _calls_macro(text, name):
                called[name] = sql
                pending.append(sql)
    return called


@dataclass
class DbtModel:
    """A model of the root project and the Data Vault call it makes."""

    unique_id: str
    node: dict[str, Any]
    capture: ModelCapture | None = None
    call: DvCall | None = None
    # An issue already says why it isn't imported (render failed, macro
    # unsupported)
    reported: bool = False

    @property
    def name(self) -> str:
        return str(self.node.get("name") or "")

    @property
    def path(self) -> str:
        return str(self.node.get("original_file_path") or self.node.get("path") or "")

    @property
    def macro(self) -> str | None:
        return self.call.macro if self.call else None

    @property
    def description(self) -> str | None:
        return str(self.node.get("description") or "").strip() or None

    def yaml_columns(self) -> dict[str, dict[str, Any]]:
        """The columns its YAML describes, by lowercased name."""
        return {
            str(name).lower(): column
            for name, column in (self.node.get("columns") or {}).items()
            if isinstance(column, dict)
        }

    def location(self, parameter: str | None = None) -> IssueLocation:
        return IssueLocation(
            file=self.path, node_id=self.unique_id, parameter=parameter
        )


class ProjectIndex:
    """The root project's models, sources and the nodes stages can read."""

    def __init__(
        self,
        artifacts: DbtArtifacts,
        *,
        exclude_folders: tuple[str, ...] | list[str] = (),
        import_business_vault: bool = False,
    ) -> None:
        self.artifacts = artifacts
        self.issues: list[Issue] = []
        self.models: dict[str, DbtModel] = {}
        self._exclude_folders = [
            folder for folder in map(_normalized_folder, exclude_folders) if folder
        ]
        self._import_business_vault = import_business_vault
        # Models left out, by unique id: the folder that leaves them out, and
        # the Data Vault macro of those read before
        self.left_out: dict[str, str] = {}
        self._own_versions: list[str] = []
        self.left_out_macros: dict[str, str | None] = {}
        self.by_name: dict[str, DbtModel] = {}
        # Nodes a ref() can name, by name: the root project's first.
        self._referable: dict[str, list[dict[str, Any]]] = {}
        root = artifacts.project_name
        for unique_id, node in artifacts.nodes.items():
            if node.get("resource_type") not in _REFERABLE:
                continue
            candidates = self._referable.setdefault(str(node.get("name") or ""), [])
            if node.get("package_name") == root:
                candidates.insert(0, {**node, "unique_id": unique_id})
            else:
                candidates.append({**node, "unique_id": unique_id})
        self._sources: dict[tuple[str, str], dict[str, Any]] = {}
        for unique_id, node in artifacts.sources.items():
            key = (str(node.get("source_name") or ""), str(node.get("name") or ""))
            # The root project's sources win over a package's of the same name
            if key not in self._sources or node.get("package_name") == root:
                self._sources[key] = {**node, "unique_id": unique_id}
        # Relationships tests: (model, lowercased column) -> the models the
        # column references
        self._relationships: dict[tuple[str, str], list[str]] = {}
        for node in artifacts.nodes.values():
            self._add_relationship(node)

    # -- capturing ------------------------------------------------------------

    def capture(self) -> None:
        """Render every model of the root project and interpret its call."""
        artifacts = self.artifacts
        project_vars = artifacts.project_vars
        macros = artifacts.project_macros()
        wrappers = _wrapper_macros(macros)
        # The project's own versions of datavault4dbt's entity macros
        self._own_versions = sorted(name for name in macros if name in ENTITY_MACROS)
        for unique_id, node in sorted(artifacts.models().items()):
            model = DbtModel(unique_id=unique_id, node=node)
            self.models[unique_id] = model
            self.by_name.setdefault(model.name, model)
            excluded = self._excluded_folder(model.path)
            if excluded is not None:
                self.left_out[unique_id] = excluded
                continue  # not read at all
            if node.get("language", "sql") == "sql":
                raw_code = str(node.get("raw_code") or "")
                called = _called_wrappers(raw_code, wrappers)
                # Rendered only with a Data Vault call written in it
                if called or _calls_package(raw_code):
                    model.capture = capture_model(
                        raw_code,
                        project_vars=project_vars,
                        adapter_type=artifacts.adapter_type,
                        project_macros=called,
                    )
                    self._interpret(model)
            self._leave_out_business_vault(model)

    @property
    def excluded_folders(self) -> list[str]:
        """The folders the caller excludes, normalized."""
        return list(self._exclude_folders)

    def _excluded_folder(self, path: str) -> str | None:
        """The folder the caller excludes that holds ``path``."""
        normalized = _normalized_folder(path)
        for folder in self._exclude_folders:
            if normalized.startswith(folder + "/"):
                return folder
        return None

    def _leave_out_business_vault(self, model: DbtModel) -> None:
        """Leave out a Business Vault model TurboVault doesn't model itself,
        with what reading it reported. One that can't be read keeps its
        error: it may be a PIT."""
        if self._import_business_vault:
            return
        folder = business_vault_folder(model.path)
        if folder is None:
            return
        if model.call is not None and model.call.macro in BUSINESS_VAULT_KEPT:
            return
        capture = model.capture
        if capture is not None and capture.error and model.reported:
            return
        self.left_out[model.unique_id] = folder
        self.left_out_macros[model.unique_id] = model.macro
        model.call = None
        self.issues = [
            issue
            for issue in self.issues
            if issue.location is None or issue.location.node_id != model.unique_id
        ]

    def _interpret(self, model: DbtModel) -> None:
        capture = model.capture
        assert capture is not None
        calls = capture.package_calls
        entity_calls = [
            call
            for call in calls
            if call.package == "datavault4dbt" and call.macro in ENTITY_MACROS
        ]
        if capture.error and not entity_calls:
            raw_code = str(model.node.get("raw_code") or "")
            if any(_calls_macro(raw_code, name) for name in self._own_versions):
                return  # reported with the project's own version (spec D50)
            model.reported = True
            self._issue(
                model,
                "error",
                Code.DBT_MODEL_RENDER_FAILED,
                f"Model '{model.name}' can't be read: {capture.error}",
                suggestion=(
                    "Check that the model's Jinja parses with dbt; macros of "
                    "other packages and var() calls without a value are the "
                    "usual causes."
                ),
            )
            return
        if not entity_calls:
            unsupported = [
                call
                for call in calls
                if call.package != "datavault4dbt" or call.macro in UNSUPPORTED_MACROS
            ]
            if unsupported:
                call = unsupported[0]
                model.reported = True
                self._issue(
                    model,
                    "error",
                    Code.DBT_MACRO_UNSUPPORTED,
                    f"Model '{model.name}' calls {call.package}.{call.macro}(), "
                    "which the import doesn't support: it stays in the dbt project",
                )
            return
        if len(entity_calls) > 1:
            self._issue(
                model,
                "warning",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"Model '{model.name}' makes {len(entity_calls)} Data Vault calls; "
                f"only the first, {entity_calls[0].macro}(), is imported",
            )
        model.call = interpret(entity_calls[0])
        for note in model.call.notes:
            self._issue(
                model,
                note.severity,
                note.code,
                f"{model.name}: {note.message}",
                parameter=note.parameter,
            )

    # -- lookups --------------------------------------------------------------

    def referable(self, name: str, package: str | None = None) -> dict[str, Any] | None:
        """The node ``ref(package, name)`` reads: a model, seed or snapshot."""
        candidates = self._referable.get(name) or []
        if package:
            candidates = [c for c in candidates if c.get("package_name") == package]
        return candidates[0] if candidates else None

    def source(self, source_name: str, table: str) -> dict[str, Any] | None:
        """The source table ``source(source_name, table)`` reads."""
        found = self._sources.get((source_name, table))
        if found is not None:
            return found
        lowered = (source_name.lower(), table.lower())
        return next(
            (
                node
                for (name, tbl), node in self._sources.items()
                if (name.lower(), tbl.lower()) == lowered
            ),
            None,
        )

    def _add_relationship(self, node: dict[str, Any]) -> None:
        """Note a relationships test: a column referencing another model's."""
        meta = node.get("test_metadata") or {}
        if node.get("resource_type") != "test" or meta.get("name") not in (
            _RELATIONSHIPS_TESTS
        ):
            return
        kwargs = meta.get("kwargs") or {}
        column = str(node.get("column_name") or kwargs.get("column_name") or "")
        tested = node.get("attached_node")
        if not tested:
            # Before dbt 1.5: the model is the one the test's `model` refs
            model = _REF_CALL.search(str(kwargs.get("model") or ""))
            tested = self._model_id(model.group(1)) if model else None
        to = _REF_CALL.search(str(kwargs.get("to") or ""))
        target = self._model_id(to.group(1)) if to else None
        if not (column and tested and target) or target == tested:
            return
        targets = self._relationships.setdefault((str(tested), column.lower()), [])
        if target not in targets:
            targets.append(target)

    def _model_id(self, name: str) -> str | None:
        """The unique id of the model, seed or snapshot a ref() names."""
        candidates = self._referable.get(name) or []
        return str(candidates[0]["unique_id"]) if candidates else None

    def tested_references(self, unique_id: str) -> list[str]:
        """The models any column of a model references by relationships
        tests (unique ids)."""
        found: list[str] = []
        for (tested, _column), targets in self._relationships.items():
            if tested == unique_id:
                found.extend(t for t in targets if t not in found)
        return found

    def referenced(self, unique_id: str, column: str) -> list[str]:
        """The models a column of a model references by relationships tests
        (unique ids)."""
        return list(self._relationships.get((unique_id, column.lower()), []))

    def project_sources(self) -> list[dict[str, Any]]:
        """The source tables the root project declares, outside the excluded
        folders; a package's sources are the package's to declare."""
        root = self.artifacts.project_name
        return [
            node
            for node in self._sources.values()
            if node.get("package_name") == root
            and self._excluded_folder(str(node.get("original_file_path") or "")) is None
        ]

    def upstream_sources(self, unique_id: str) -> list[dict[str, Any]]:
        """The source tables a node reads, directly or through other nodes.

        Nearest first (breadth-first along the parent map).
        """
        parent_map = self.artifacts.parent_map
        seen = {unique_id}
        queue = [unique_id]
        found: list[dict[str, Any]] = []
        while queue:
            current = queue.pop(0)
            for parent in parent_map.get(current) or []:
                if parent in seen:
                    continue
                seen.add(parent)
                if parent.startswith("source."):
                    node = self.artifacts.sources.get(parent)
                    if node is not None:
                        found.append({**node, "unique_id": parent})
                else:
                    queue.append(parent)
        return found

    def models_with(self, *macros: str) -> list[DbtModel]:
        """The models calling one of ``macros``, in a stable order."""
        return [
            model
            for model in self.models.values()
            if model.call is not None and model.call.macro in macros
        ]

    def target_database(self) -> str | None:
        """The database most models build into: the target's."""
        counts = Counter(
            node.get("database")
            for node in self.artifacts.models().values()
            if node.get("database")
        )
        return counts.most_common(1)[0][0] if counts else None

    @staticmethod
    def folder_of(node: dict[str, Any]) -> str:
        """The folder of a node's file, relative to the project."""
        path = str(node.get("original_file_path") or node.get("path") or "")
        return str(PurePosixPath(path).parent) if path else ""

    # -- issues ---------------------------------------------------------------

    def _issue(
        self,
        model: DbtModel,
        severity: str,
        code: str,
        message: str,
        *,
        parameter: str | None = None,
        suggestion: str | None = None,
    ) -> None:
        self.issues.append(
            make_issue(
                severity=severity,  # type: ignore[arg-type]
                code=code,
                stage="parse",
                message=message,
                location=model.location(parameter),
                suggestion=suggestion,
            )
        )
