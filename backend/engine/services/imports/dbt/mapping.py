"""
Mapping a datavault4dbt project to TurboVault entities (spec §7).

Works from the interpreted calls of ``index.ProjectIndex``:

- stages become source tables (a dbt source) or pre-stages (a model the
  stage reads), with their record source, load date, stage options, missing,
  derived and prejoined columns (§7.1-7.3);
- Hubs, Links and Satellites map their columns to the stage columns they
  load, which are the table's source, derived or prejoined columns (§7.4,
  7.5). Effectivity and record-tracking Satellites become their Hub's or
  Link's.

Names are kept (D3): a model's name is stored only where it differs from
what the project's naming patterns give (D22). Whatever can't be mapped is
reported on its model and left out; its entity is recorded as skipped, so
``replace_all`` doesn't delete the project's copy.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from engine.services.export.model_outputs import (
    apply_pattern,
    dbt_source_name,
    entity_base_name,
    satellite_pattern,
)
from engine.services.imports.dbt.artifacts import DbtArtifacts
from engine.services.imports.dbt.business_vault import BusinessVaultMapping
from engine.services.imports.dbt.conventions import (
    GROUP_TAGGED,
    group_candidates,
    group_folder,
    in_layer_folder,
    is_kind_folder,
    model_tags,
)
from engine.services.imports.dbt.datavault4dbt import (
    ENTITY_MACROS,
    as_list,
    column_name,
    flag,
    normalize_derived_columns,
    normalize_hashdiff,
    normalize_hashed_columns,
    normalize_payload,
    normalize_prejoins,
    normalize_source_models,
    stage_source,
)
from engine.services.imports.dbt.extract import is_unresolved
from engine.services.imports.dbt.index import DbtModel, ProjectIndex
from engine.services.imports.dbt.project_settings import ProjectSettingsMapping
from engine.services.imports.dbt.source_properties import SourcePropertiesMapping
from engine.services.imports.domain import (
    CLEAR,
    DDerivedColumn,
    DHub,
    DHubColumn,
    DHubSourceMapping,
    DLink,
    DLinkColumn,
    DLinkHubReference,
    DLinkHubSourceMapping,
    DLinkSourceMapping,
    DModelOutput,
    DomainModel,
    DPrejoin,
    DPrejoinExtractionColumn,
    DSatellite,
    DSatelliteColumn,
    DSkipped,
    DSourceColumn,
    DSourceSystem,
    DSourceTable,
    link_hub_problem,
)
from engine.services.imports.errors import Code, make_issue
from engine.services.imports.types import DbtSource, EntityRef, Issue, IssueLocation
from engine.services.runtime_config import EngineRuntimeConfig
from engine.services.source_values import DEFAULT_LOAD_DATE, fill_placeholders

# Satellite macros and the TurboVault type they map to.
_SATELLITE_TYPES = {
    "sat_v0": "standard",
    "ma_sat_v0": "multi_active",
    "nh_sat": "non_historized",
    "ref_sat_v0": "reference",
}
# v1 macros and the parameter naming their v0 model.
_V1_MACROS = {"sat_v1": "sat_v0", "ma_sat_v1": "sat_v0", "ref_sat_v1": "ref_sat_v0"}

_PLACEHOLDER = re.compile(r"\[\[\s*(\w+)\s*\]\]")


def map_project(
    artifacts: DbtArtifacts,
    source: DbtSource,
    runtime_config: EngineRuntimeConfig | None = None,
) -> tuple[DomainModel, list[Issue], set[str]]:
    """Map the project's models; returns the domain model, its issues and the
    nodes it read (models, and seeds or snapshots read as pre-stages)."""
    mapper = _Mapper(artifacts, source, runtime_config or EngineRuntimeConfig())
    domain, issues = mapper.run()
    return domain, issues, set(mapper._mapped)


def invert_pattern(pattern: str, name: str) -> dict[str, str] | None:
    """The placeholder values for which ``pattern`` gives ``name``, or None.

    ``invert_pattern("[[ satellite_name ]]_v0", "customer_s_v0")`` is
    ``{"satellite_name": "customer_s"}``.
    """
    parts: list[str] = []
    names: list[str] = []
    position = 0
    for match in _PLACEHOLDER.finditer(pattern):
        parts.append(re.escape(pattern[position : match.start()]))
        key = match.group(1)
        if key in names:
            parts.append(f"(?P={key})")
        else:
            names.append(key)
            parts.append(f"(?P<{key}>.+)")
        position = match.end()
    parts.append(re.escape(pattern[position:]))
    found = re.fullmatch("".join(parts), name)
    if found is None:
        return None
    return {key: found.group(key) for key in names}


# ---------------------------------------------------------------------------
# What the mapping keeps about a stage
# ---------------------------------------------------------------------------


@dataclass
class _Stage:
    model: DbtModel
    system: DSourceSystem
    table: DSourceTable
    # The stage's hash keys and hash diffs: name -> stage columns / spec.
    hashkeys: dict[str, list[str]] = field(default_factory=dict)
    hashdiffs: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Columns a prejoin brings in: lowercased name -> the name as written.
    prejoined: dict[str, str] = field(default_factory=dict)

    @property
    def identifier(self) -> str:
        return self.table.identifier

    def hashkey(self, name: str) -> list[str] | None:
        if name in self.hashkeys:
            return self.hashkeys[name]
        lowered = name.lower()
        return next(
            (cols for key, cols in self.hashkeys.items() if key.lower() == lowered),
            None,
        )


@dataclass
class _HubInfo:
    hub: DHub
    model: DbtModel
    # The stages it loads from, with the stage hash key each loads.
    stages: dict[str, str] = field(default_factory=dict)

    @property
    def business_keys(self) -> list[DHubColumn]:
        kinds = ("business_key", "reference_key")
        return [column for column in self.hub.columns if column.column_type in kinds]


@dataclass
class _LinkInfo:
    link: DLink
    model: DbtModel
    stages: list[str] = field(default_factory=list)


# What TurboVault's satellite templates call a satellite without description
# ("Standard satellite for CUSTOMER_H"), by the satellite's type.
_SATELLITE_DESCRIPTION_KINDS = (
    "Standard",
    "Multi_active",
    "Multi-active",
    "Reference",
    "Non_historized",
    "Non-historized",
)


# A select of all columns (``select distinct *``, ``t.*``, dbt_utils.star())
_READS_ALL = re.compile(
    r"\bselect\s+(?:distinct\s+|top\s+\d+\s+)?(?:\w+\.)?\*|\bstar\s*\(",
    re.IGNORECASE,
)


def _first_macro_call(macros: dict[str, str]) -> Any:
    """A function giving the first project macro a model's code calls."""
    if not macros:
        return lambda code: None
    pattern = re.compile(
        r"(?<![\w.])("
        + "|".join(map(re.escape, sorted(macros, key=len, reverse=True)))
        + r")\s*\("
    )

    def first(code: str) -> str | None:
        match = pattern.search(code)
        return match.group(1) if match else None

    return first


def _reads(node: dict[str, Any], column: re.Pattern[str]) -> bool:
    """Whether a dbt node may read a column of the model it depends on: it
    names the column, or selects all columns."""
    text = _node_text(node)
    return bool(column.search(text) or _READS_ALL.search(text))


def _node_text(node: dict[str, Any]) -> str:
    """What a dbt node reads columns in: its code, and a test's column and
    arguments."""
    meta = node.get("test_metadata") or {}
    return " ".join(
        [
            str(node.get("raw_code") or ""),
            str(node.get("column_name") or ""),
            str(meta.get("kwargs") or ""),
        ]
    )


def _hub_order(
    hashed: list[str], groups: list[list[str] | None], tail: list[str]
) -> list[int] | None:
    """The order of the Hubs' key groups that, followed by ``tail``, gives
    ``hashed``; None when no order does (all lowercased)."""
    if any(group is None for group in groups):
        return None
    if tail:
        if hashed[-len(tail) :] != tail:
            return None
        hashed = hashed[: -len(tail)]
    order: list[int] = []
    unused = list(range(len(groups)))
    while hashed:
        for index in unused:
            group = groups[index] or []
            if group and hashed[: len(group)] == group:
                order.append(index)
                unused.remove(index)
                hashed = hashed[len(group) :]
                break
        else:
            return None
    return order if not unused else None


def _in_hashdiff_order(
    entries: list[dict[str, Any]], hashdiff_order: list[str]
) -> list[dict[str, Any]]:
    """A multi-active satellite's columns in its hash diff's order.

    datavault4dbt lists the multi-active keys apart from the payload; the
    stage's hash diff, which hashes them all, has the satellite's own order.
    Used only when it hashes exactly these columns, with the payload in the
    order the satellite lists it.
    """

    def key(entry: dict[str, Any]) -> str:
        alias = str(entry["alias"]).lower()
        return alias if alias in hashdiff_order else str(entry["column"]).lower()

    keys = [key(entry) for entry in entries]
    if sorted(keys) != sorted(hashdiff_order):
        return entries
    payload = [k for k, entry in zip(keys, entries, strict=True) if not entry["ma"]]
    if [k for k in hashdiff_order if k in payload] != payload:
        return entries
    rank = {name: index for index, name in enumerate(hashdiff_order)}
    return sorted(entries, key=lambda entry: rank[key(entry)])


# ---------------------------------------------------------------------------
# A table's columns
# ---------------------------------------------------------------------------
# Columns are found by name in any case, but a table may have columns whose
# names differ in case only (quoted identifiers): those stay apart. A column
# is keyed by its lowercased name; a second spelling of it by its own.


def _add_column(columns: dict[str, DSourceColumn], column: DSourceColumn) -> None:
    key = column.name.lower()
    held = columns.get(key)
    if held is None:
        columns[key] = column
    elif all(other.name != column.name for other in columns.values()):
        if column.name == key:
            # The lowercase spelling takes the lowercase key; the other keeps
            # its place under its own spelling
            items = [(held.name if k == key else k, v) for k, v in columns.items()]
            columns.clear()
            columns.update(items)
        columns[column.name] = column


def _same_join(a: DPrejoin, b: DPrejoin) -> bool:
    """Whether two prejoins join the same tables on the same columns."""
    return (
        a.source_table_identifier == b.source_table_identifier
        and a.target_table_identifier == b.target_table_identifier
        and {c.lower() for c in a.source_join_columns}
        == {c.lower() for c in b.source_join_columns}
        and {c.lower() for c in a.target_join_columns}
        == {c.lower() for c in b.target_join_columns}
    )


def _find_column(columns: dict[str, DSourceColumn], name: str) -> DSourceColumn | None:
    """The column of that name: spelled alike, else in any case."""
    exact = columns.get(name)
    if exact is not None and exact.name == name:
        return exact
    lowered = columns.get(name.lower())
    if lowered is not None:
        return lowered
    return next(
        (column for column in columns.values() if column.name.lower() == name.lower()),
        None,
    )


# ---------------------------------------------------------------------------
# The mapper
# ---------------------------------------------------------------------------


class _Mapper(BusinessVaultMapping, ProjectSettingsMapping, SourcePropertiesMapping):
    def __init__(
        self,
        artifacts: DbtArtifacts,
        source: DbtSource,
        runtime_config: EngineRuntimeConfig,
    ) -> None:
        self.artifacts = artifacts
        self.source = source
        self.config = runtime_config
        self.index = ProjectIndex(
            artifacts,
            exclude_folders=source.exclude_folders,
            import_business_vault=source.import_business_vault,
        )
        self.domain = DomainModel()
        self.issues: list[Issue] = []
        # Systems of pre-stages placed in a schema of their name (no dbt
        # source gave them one yet)
        self._placed_systems: set[str] = set()
        self._target_database: str | None = None
        self.stages: dict[str, _Stage] = {}
        # Tables the import added columns to without knowing them.
        self._unknown_columns: dict[str, list[str]] = {}
        self.hubs: dict[str, _HubInfo] = {}
        self.links: dict[str, _LinkInfo] = {}
        # Tables a model reads with single-batch logic.
        self._single_batch_tables: set[str] = set()
        # Models the mapping used (for the "not mapped" report).
        self._mapped: set[str] = set()
        # What was left out, for the entities depending on it: stage names,
        # and the hash keys of Hubs and Links (lowercased) with their names.
        self._skipped_stages: set[str] = set()
        self._skipped_keys: dict[str, str] = {}
        self._warned: set[tuple[str, ...]] = set()
        # Satellites and snapshot controls by the names of their models.
        self._sats_by_model: dict[str, str] = {}
        self._skipped_sat_models: set[str] = set()
        self._controls_by_model: dict[str, str] = {}
        # The models of each entity, by (entity type, name): groups, settings.
        self._models_of: dict[tuple[str, str], list[DbtModel]] = {}
        # Every mapped model whose output the import fills (project_settings)
        self._tracked_outputs: list = []
        # What the project's settings are inferred from (project_settings):
        # the stages' options, and each table's record source, load date and
        # static part as the models set them (before _finish_tables stores
        # them relative to the project's).
        self._stage_option_values: dict[str, list[bool]] = {
            "include_source_columns": [],
            "enable_ghost_records": [],
        }
        self._value_samples: dict[str, list[tuple[dict[str, str], str | None]]] = {}
        # Derived columns that only rename a link's dependent child key, as
        # generated links have them (D23): (table identifier, lowercased name)
        self._link_renames: set[tuple[str, str]] = set()
        # Effectivity and record-tracking satellites: TurboVault generates one of
        # each per hub or link, from a flag. Model name (lowercased) -> (kind,
        # parent type, parent name); and the first model of each kind per parent.
        self._flag_satellites: dict[str, tuple[str, str, str]] = {}
        self._flag_satellite_models: dict[tuple[str, str, str], str] = {}

    # -- entry --------------------------------------------------------------

    def run(self) -> tuple[DomainModel, list[Issue]]:
        self.index.capture()
        self.issues.extend(self.index.issues)
        self._target_database = self.index.target_database()
        for model in sorted(self.index.models_with("stage"), key=self._stage_order):
            self._map_stage(model)
        self._add_project_sources()
        for model in self.index.models_with("hub", "ref_hub"):
            self._map_hub(model)
        for model in self.index.models_with("link", "nh_link"):
            self._map_link(model)
        v1_by_v0 = self._v1_models()
        for model in self.index.models_with(*_SATELLITE_TYPES):
            self._map_satellite(model, v1_by_v0)
        for model in self.index.models_with("eff_sat_v0"):
            self._map_effectivity_satellite(model)
        for model in self.index.models_with("rec_track_sat"):
            self._map_record_tracking_satellite(model)
        self._map_snapshot_controls()
        for model in self.index.models_with("pit"):
            self._map_pit(model)
        for model in self.index.models_with("ref_table"):
            self._map_reference_table(model)
        self._keep_stage_hash_columns()
        self._assign_groups()
        self._apply_model_settings()
        self._finish_tables()
        self._finish_sources()
        self.domain.project_settings = self._project_settings()
        self._report_unmapped()
        return self.domain, self.issues

    def _among_the_vault(self) -> dict[str, str]:
        """Models that sit among the Data Vault, by unique id: where.

        In a folder with a Hub, Link, Satellite, PIT or reference table built
        with datavault4dbt, or read by one (ref() or a relationships test),
        whether that one is imported or not.
        """
        entities = [
            model
            for model in self.index.models.values()
            if model.macro not in (None, "stage")
        ]
        folders = {str(PurePosixPath(model.path).parent) for model in entities}
        among: dict[str, str] = {}
        for model in entities:
            node = model.node
            read = [
                *((node.get("depends_on") or {}).get("nodes") or []),
                *self.index.tested_references(model.unique_id),
            ]
            for unique_id in read:
                among.setdefault(
                    str(unique_id),
                    f"is read by the {model.macro} '{model.name}'",
                )
        for model in self.index.models.values():
            folder = str(PurePosixPath(model.path).parent)
            if model.path and folder in folders:
                among[model.unique_id] = (
                    f"sits among the Data Vault models in '{folder}'"
                )
        return among

    def _report_by_macro(self, by_macro: dict[str, list[DbtModel]]) -> None:
        """One warning per project macro whose callers aren't imported."""
        files = self.index.artifacts.project_macro_files()
        for macro, models in sorted(by_macro.items()):
            names = sorted(model.name for model in models)
            one = len(names) == 1
            count = f"{len(names)} model{'' if one else 's'}"
            listed = ", ".join(names[:10])
            if len(names) > 10:
                listed += f" and {len(names) - 10} more"
            stays = (
                "it isn't imported and stays"
                if one
                else ("they aren't imported and stay")
            )
            if macro in ENTITY_MACROS:
                message = (
                    f"{count} call{'s' if one else ''} the project's own "
                    f"{macro}(), named like datavault4dbt's macro: the import reads "
                    f"datavault4dbt's macros only, so {stays} in the dbt project "
                    f"({listed})"
                )
                suggestion = (
                    f"TurboVault generates datavault4dbt.{macro}(yaml_metadata=...). "
                    "To keep the project's version, make it a dispatch "
                    f"implementation (<adapter>__{macro}) with datavault4dbt's "
                    f"parameters, and call datavault4dbt.{macro}() in the models."
                )
            else:
                message = (
                    f"{count} among the Data Vault models call{'s' if one else ''} "
                    f"the project macro {macro}(), which calls no datavault4dbt "
                    f"entity macro: {stays} in the dbt project ({listed})"
                )
                suggestion = (
                    "Build them with datavault4dbt's macros to import them, or keep "
                    "maintaining them in the dbt project."
                )
            self.issues.append(
                make_issue(
                    severity="warning",
                    code=Code.DBT_ENTITY_NOT_DATAVAULT4DBT,
                    stage="parse",
                    message=message,
                    location=IssueLocation(file=files.get(macro) or None),
                    suggestion=suggestion,
                )
            )

    def _report_left_out(self) -> None:
        """One note per folder whose models the import leaves out."""
        by_folder: dict[str, list[str]] = {}
        for unique_id, folder in self.index.left_out.items():
            if unique_id not in self._mapped:  # not read as a pre-stage
                by_folder.setdefault(folder, []).append(unique_id)
        excluded = {f.lower() for f in self.index.excluded_folders}
        for folder, ids in sorted(by_folder.items()):
            count = f"{len(ids)} model{'s' if len(ids) != 1 else ''}"
            if folder.lower() in excluded:
                message = (
                    f"{count} of the excluded folder '{folder}' left out: "
                    f"{'it stays' if len(ids) == 1 else 'they stay'} in the dbt "
                    "project"
                )
                suggestion = None
            else:
                kinds = Counter(
                    self.index.left_out_macros.get(unique_id) or "other"
                    for unique_id in ids
                )
                listed = ", ".join(f"{n} {macro}" for macro, n in sorted(kinds.items()))
                message = (
                    f"{count} of the Business Vault folder '{folder}' left out "
                    f"({listed}): business Hubs, Links and Satellites stay in the "
                    "dbt project. PITs, reference tables and snapshot controls "
                    "there are imported"
                )
                suggestion = (
                    "To import them as Raw Vault entities, import the Business "
                    "Vault too (CLI: --import-business-vault)"
                )
            self.issues.append(
                make_issue(
                    severity="info",
                    code=Code.DBT_MODELS_LEFT_OUT,
                    stage="parse",
                    message=message,
                    location=IssueLocation(file=folder),
                    suggestion=suggestion,
                )
            )

    # -- issues ---------------------------------------------------------------

    def _issue(
        self,
        model: DbtModel | None,
        severity: str,
        code: str,
        message: str,
        *,
        parameter: str | None = None,
        entity: EntityRef | None = None,
        suggestion: str | None = None,
    ) -> None:
        self.issues.append(
            make_issue(
                severity=severity,  # type: ignore[arg-type]
                code=code,
                stage="parse",
                message=message,
                location=model.location(parameter) if model else None,
                entity=entity,
                suggestion=suggestion,
            )
        )

    def _skip(
        self, entity_type: str, name: str, reason: str, *, hashkey: str | None = None
    ) -> None:
        self.domain.skipped[(entity_type, name)] = DSkipped(
            entity_type=entity_type,
            name=name,
            reason=reason,  # type: ignore[arg-type]
        )
        if hashkey:
            self._skipped_keys.setdefault(hashkey.lower(), name)

    def _depends_on_skipped(
        self, model: DbtModel, what: str, *, parameter: str | None = None
    ) -> None:
        """Note an entity left out because one it needs is left out."""
        self._issue(
            model,
            "warning",
            Code.ENTITY_DEPENDS_ON_SKIPPED,
            f"'{model.name}' is left out: it needs {what}, which is left out "
            "(see the error there)",
            parameter=parameter,
        )

    def _description(self, text: Any, *defaults: str) -> str | None:
        """A description to import; none for one of ``defaults``, what
        TurboVault's templates write for a model without a description."""
        if not self.source.import_descriptions:
            return None
        text = str(text or "").strip()
        return text if text and text not in defaults else None

    # -- sources --------------------------------------------------------------

    def _location(self, node: dict[str, Any]) -> tuple[str, str | None]:
        """Where a dbt source (or model) lives: its schema and database (None:
        the target's)."""
        schema = str(node.get("schema") or "")
        if "unrendered_database" in node:
            database = node.get("unrendered_database") or None
        else:
            database = node.get("database") or None
            if database == self._target_database:
                database = None
        return schema, str(database) if database else None

    def _source_spelling(self, node: dict[str, Any]) -> str | None:
        """A source system's name as TurboVault spells it, where its generated
        files name it: a stage's default description ("Staging model for
        Customer from TPCH" for the dbt source ``tpch``), or a table's in the
        sources.yml TurboVault wrote before spec D48 ("Source table from
        TPCH")."""
        source_name = str(node.get("source_name") or "")
        match = re.fullmatch(
            r"Source table from (.+)", str(node.get("description") or "").strip()
        )
        if match and dbt_source_name(match.group(1)) == source_name:
            return match.group(1)
        return self._stage_spellings().get(source_name)

    def _stage_spellings(self) -> dict[str, str]:
        """The spellings the stages' default descriptions give their dbt
        sources, by dbt source name."""
        if not hasattr(self, "_spellings"):
            self._spellings: dict[str, str] = {}
            for model in self.index.models_with("stage"):
                read = stage_source(model.call.params.get("source_model"))
                match = re.fullmatch(
                    r"Staging model for .+ from (.+)",
                    str(model.node.get("description") or "").strip(),
                )
                if read is None or read[0] != "source" or match is None:
                    continue
                source_name = read[1][0]
                if dbt_source_name(match.group(1)) == source_name:
                    self._spellings.setdefault(source_name, match.group(1))
        return self._spellings

    def _system_for(
        self, node: dict[str, Any], *, name: str | None = None
    ) -> DSourceSystem:
        """The source system of a dbt source (or, with ``name``, of a model).

        One per dbt source, by its name, like TurboVault's: several may read
        one schema.
        """
        schema, database = self._location(node)
        system_name = (
            name
            or self._source_spelling(node)
            or str(node.get("source_name") or schema)
        )
        system = self._system_named(system_name)
        if system is not None:
            if system.name in self._placed_systems:
                # The pre-stages' system of that name: it lives where this
                # source does
                self._placed_systems.discard(system.name)
                system.schema_name, system.database_name = schema, database
            return system
        system = DSourceSystem(
            name=system_name,
            schema_name=schema,
            database_name=database,
            description=(
                self._description(node.get("source_description"))
                if name is None
                else None
            ),
            # dbt sets these on stages only: tables inherit nothing else.
            include_source_columns=CLEAR,
            enable_ghost_records=CLEAR,
            delivery_method=CLEAR,
        )
        self.domain.source_systems[system.name] = system
        return system

    def _columns(
        self,
        unique_id: str,
        yaml_columns: dict[str, Any],
        *,
        types: Any = None,
    ) -> dict[str, DSourceColumn]:
        """A node's columns: the YAML's names and types, the catalog's for the rest.

        Ordered like the catalog (the warehouse's order) when there is one.
        ``types``: more column types by name (a seed's ``column_types``), for
        the columns neither gives one; columns only they name are added.
        """
        catalog = self.artifacts.catalog_columns(unique_id) or {}
        described: list[DSourceColumn] = []
        for key, column in yaml_columns.items():
            if not isinstance(column, dict):
                continue
            described.append(
                DSourceColumn(
                    name=str(column.get("name") or key),
                    datatype=str(column.get("data_type") or "") or None,
                    description=self._description(column.get("description")),
                    is_missing=False,
                )
            )
        ordered: list[DSourceColumn] = []
        for catalog_name, catalog_type in catalog.items():
            # The YAML's column of that name, else of that name in any case
            column = next(
                (c for c in described if c.name == catalog_name), None
            ) or next(
                (c for c in described if c.name.lower() == catalog_name.lower()), None
            )
            if column is None:
                column = DSourceColumn(
                    name=catalog_name, datatype=catalog_type or None, is_missing=False
                )
            else:
                described.remove(column)
                if column.datatype is None:
                    column.datatype = catalog_type or None
            ordered.append(column)
        result: dict[str, DSourceColumn] = {}
        for column in [*ordered, *described]:
            _add_column(result, column)
        for name, datatype in types.items() if isinstance(types, dict) else []:
            column = _find_column(result, str(name))
            if column is None:
                _add_column(
                    result,
                    DSourceColumn(
                        name=str(name), datatype=str(datatype) or None, is_missing=False
                    ),
                )
            elif column.datatype is None:
                column.datatype = str(datatype) or None
        return result

    def _source_table(self, node: dict[str, Any]) -> tuple[DSourceSystem, DSourceTable]:
        """The source table of a dbt source table, created on first use."""
        system = self._system_for(node)
        physical = str(node.get("name") or "")
        identifier = f"{system.name}|{physical}"
        table = system.tables.get(identifier)
        if table is None:
            table = DSourceTable(
                identifier=identifier,
                physical_name=physical,
                description=self._description(
                    node.get("description"), f"Source table from {system.name}"
                ),
                table_type="physical",
                columns=self._columns(node["unique_id"], node.get("columns") or {}),
            )
            system.tables[identifier] = table
            # Its dbt properties, file and tests: _finish_sources
            self._note_source_node(system, identifier, node)
        return system, table

    def _kept_in_dbt(self, node: dict[str, Any]) -> str:
        """What of a pre-stage stays in the dbt project, for the report."""
        package = node.get("package_name")
        if package and package != self.artifacts.project_name:
            return f"the model of the package '{package}'"
        return {
            "seed": "the seed",
            "snapshot": "the dbt snapshot",
        }.get(str(node.get("resource_type")), "its model")

    def _prestage_system(self, model: DbtModel, node: dict[str, Any]) -> DSourceSystem:
        """The source system of a pre-stage.

        That of the sources it reads (lineage). Without any (a seed, a model
        reading none): the one its stage's name gives (``stg__crm__x``: crm),
        else one named after its folder. Such a system is found by name: a
        dbt source of that name joins it later (``_system_for``).
        """
        upstream = self.index.upstream_sources(node["unique_id"])
        if upstream:
            return self._system_for(upstream[0])
        named = (invert_pattern(self.config.stage_naming, model.name) or {}).get(
            "source_system"
        )
        folder = self.index.folder_of(node).rstrip("/").split("/")[-1]
        name = named or folder or str(node.get("schema") or "")
        system = self._system_named(name)
        if system is None:
            # dbt gives a system of pre-stages no schema: it is placed in a
            # schema of its name, until a dbt source of the name gives it its
            # own
            _, database = self._location(node)
            system = DSourceSystem(
                name=name,
                schema_name=dbt_source_name(name),
                database_name=database,
                include_source_columns=CLEAR,
                enable_ghost_records=CLEAR,
                delivery_method=CLEAR,
            )
            self._placed_systems.add(system.name)
            self.domain.source_systems[system.name] = system
        return system

    def _system_named(self, name: str) -> DSourceSystem | None:
        """The source system of that name, as dbt names it (any case)."""
        wanted = dbt_source_name(name)
        return next(
            (
                system
                for system in self.domain.source_systems.values()
                if dbt_source_name(system.name) == wanted
            ),
            None,
        )

    def _stage_order(self, model: DbtModel) -> tuple[int, str]:
        """Stages in the order they get their tables.

        Several stages may read one pre-stage model; the one named like it
        (``stg__crm__orders`` for ``pstg__crm__orders``) comes first and gets
        its table, the others get pre-stages named after themselves.
        """
        read = stage_source(model.call.params.get("source_model"))
        if read is not None and read[0] == "model":
            prestage = invert_pattern(self.config.prestage_naming, read[1]) or {}
            stage = invert_pattern(self.config.stage_naming, model.name) or {}
            table = prestage.get("source_table") or read[1]
            if (stage.get("source_table") or model.name).lower() != table.lower():
                return 1, model.unique_id
        return 0, model.unique_id

    def _prestage_table(
        self, model: DbtModel, node: dict[str, Any], *, own_table: bool = False
    ) -> tuple[DSourceSystem, DSourceTable]:
        """The pre-stage a stage reads: a model, seed or snapshot of the project
        or a package.

        It belongs to the source system of the sources it reads, else to the
        one its stage's name gives (``_prestage_system``). Its model stays in
        the dbt project (D9).
        ``own_table``: another stage reads the model too, and TurboVault has
        one stage per table, so this stage gets a pre-stage of its own, named
        after the stage, reading the same model.
        """
        system = self._prestage_system(model, node)
        model_name = str(node.get("name") or "")
        # The table's name: what the pre-stage pattern makes of the model's
        # name, if it fits, else the model's name.
        values = invert_pattern(self.config.prestage_naming, model_name) or {}
        physical = model_name
        # A dbt source of the system has its table's name (the source the
        # model prepares, typically): named after its model instead (D37)
        declared = self._declared_tables(system)
        if (
            values.get("source_system", dbt_source_name(system.name))
            == dbt_source_name(system.name)
            and values.get("source_table")
            and values["source_table"].lower() not in declared
        ):
            physical = values["source_table"]
        if own_table:
            stage_values = invert_pattern(self.config.stage_naming, model.name) or {}
            physical = stage_values.get("source_table") or model.name
            # A name another table has: the stage's own, made unique.
            candidates = [physical, model.name]
            candidates += [f"{model.name}_{n}" for n in range(2, 100)]
            physical = next(
                name
                for name in candidates
                if f"{system.name}|{name}" not in system.tables
                and name.lower() not in declared
            )
        identifier = f"{system.name}|{physical}"
        table = system.tables.get(identifier)
        if table is None:
            table = DSourceTable(
                identifier=identifier,
                physical_name=physical,
                description=self._description(node.get("description")),
                table_type="prestage",
                columns=self._columns(
                    node["unique_id"],
                    node.get("columns") or {},
                    # A seed's column types are its config's (dbt loads it so)
                    types=(
                        (node.get("config") or {}).get("column_types")
                        if node.get("resource_type") == "seed"
                        else None
                    ),
                ),
                outputs={},
                reads=self._prestage_reads(node),
            )
            derived = apply_pattern(
                self.config.prestage_naming,
                source_system=dbt_source_name(system.name),
                source_table=physical.lower(),
            )
            if derived != model_name:
                table.outputs["prestage"] = DModelOutput(
                    kind="prestage", model_name=model_name
                )
            system.tables[identifier] = table
            self._mapped.add(node["unique_id"])
            self._issue(
                model,
                "warning",
                Code.DBT_PRESTAGE_MAINTAINED_IN_DBT,
                f"Stage '{model.name}' reads '{model_name}', which becomes a "
                f"pre-stage: {self._kept_in_dbt(node)} stays in the dbt project, so "
                "generate the project into this dbt project",
                parameter="source_model",
                entity=EntityRef(type="source_table", name=physical),
            )
        return system, table

    def _declared_tables(self, system: DSourceSystem) -> set[str]:
        """The lowercased names of the tables the project's dbt sources
        declare in ``system`` (see ``_add_project_sources``)."""
        wanted = dbt_source_name(system.name)
        return {
            str(node.get("name") or "").lower()
            for node in self.index.project_sources()
            if dbt_source_name(str(node.get("source_name") or "")) == wanted
        }

    def _prestage_reads(self, node: dict[str, Any]) -> list[str]:
        """A pre-stage's lineage: the project's source tables its model reads,
        directly or through other models, as table identifiers (spec D37)."""
        declared = {source["unique_id"] for source in self.index.project_sources()}
        reads: list[str] = []
        for source in self.index.upstream_sources(node["unique_id"]):
            if source["unique_id"] not in declared:
                continue  # a package's, or in an excluded folder
            identifier = self._source_table(source)[1].identifier
            if identifier not in reads:
                reads.append(identifier)
        return reads

    def _add_project_sources(self) -> None:
        """Every source table the project declares, also the ones no stage
        reads (spec D37).

        Pre-stages, prejoins and the project's other models read them, so
        TurboVault's sources.yml must go on declaring them. They get no stage
        (``_finish_tables``).
        """
        for node in self.index.project_sources():
            self._source_table(node)

    # -- stages -----------------------------------------------------------------

    def _map_stage(self, model: DbtModel) -> None:
        call = model.call
        assert call is not None
        read = stage_source(call.params.get("source_model"))
        if read is None:
            self._issue(
                model,
                "error",
                Code.DBT_VALUE_INVALID,
                f"Stage '{model.name}': source_model names no source or model",
                parameter="source_model",
            )
            self._skipped_stages.add(model.name)
            return
        kind, target = read
        if kind == "source":
            node = self.index.source(*target)
            if node is None:
                self._issue(
                    model,
                    "error",
                    Code.DBT_REFERENCE_UNRESOLVED,
                    f"Stage '{model.name}' reads source('{target[0]}', '{target[1]}'), "
                    "which the manifest doesn't define",
                    parameter="source_model",
                )
                self._skipped_stages.add(model.name)
                return
            system, table = self._source_table(node)
        else:
            node = self.index.referable(target)
            if node is None:
                self._issue(
                    model,
                    "error",
                    Code.DBT_REFERENCE_UNRESOLVED,
                    f"Stage '{model.name}' reads '{target}', which the manifest "
                    "doesn't define",
                    parameter="source_model",
                )
                self._skipped_stages.add(model.name)
                return
            system, table = self._prestage_table(model, node)
            if any(stage.table is table for stage in self.stages.values()):
                system, table = self._prestage_table(model, node, own_table=True)

        if any(stage.table is table for stage in self.stages.values()):
            self._issue(
                model,
                "error",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"Stage '{model.name}' reads the same source table as another "
                "stage; TurboVault has one stage per source table, so it is left "
                "out",
                parameter="source_model",
                suggestion=(
                    "Read the source through a model of the dbt project (a "
                    "pre-stage): several stages may read one pre-stage."
                ),
            )
            self._skipped_stages.add(model.name)
            return

        stage = _Stage(model=model, system=system, table=table)
        table.generate_stage = True
        hashkeys, hashdiffs = normalize_hashed_columns(
            call.params.get("hashed_columns")
        )
        stage.hashkeys, stage.hashdiffs = hashkeys, hashdiffs
        for name, spec in hashdiffs.items():
            if spec.get("exclude_columns"):
                self._issue(
                    model,
                    "warning",
                    Code.DBT_PARAMETER_UNSUPPORTED,
                    f"Stage '{model.name}': hash diff '{name}' lists the columns "
                    "to exclude (exclude_columns); TurboVault hashes the "
                    "Satellite's payload instead",
                    parameter="hashed_columns",
                )

        self._stage_values(stage)
        self._stage_options(stage)
        self._derived_columns(stage)
        self._prejoins(stage)
        self._multi_active(stage)
        self.stages[model.name] = stage
        self._mapped.add(model.unique_id)

        if table.outputs is None:
            table.outputs = {}
        derived = apply_pattern(
            self.config.stage_naming,
            source_system=dbt_source_name(system.name),
            source_table=table.physical_name.lower(),
        )
        if derived != model.name:
            table.outputs["stage"] = DModelOutput(kind="stage", model_name=model.name)
        self._track(table.outputs, "stage", model, system=system.name)

    def _derived_hash_columns(self) -> dict[str, set[str]]:
        """The hash columns TurboVault computes in each stage, by the stage's
        table identifier (lowercased names): the hash keys of the Hubs and
        Links loading from it, Links' references included, and its
        satellites' hash diffs."""
        derived: dict[str, set[str]] = {}

        def add(identifier: str, name: str | None) -> None:
            if name:
                derived.setdefault(identifier, set()).add(name.lower())

        for hub in self.hubs.values():
            for key in hub.business_keys:
                for mapping in key.source_mappings:
                    role = mapping.stage_hashkey_name
                    hashkey = role if isinstance(role, str) and role else None
                    add(
                        mapping.source_table_identifier, hashkey or hub.hub.hashkey_name
                    )
        for info in self.links.values():
            link = info.link
            for stage_name in info.stages:
                stage = self.stages.get(stage_name)
                if stage is not None:
                    add(stage.identifier, link.hashkey_name)
            for mapping in link.hub_source_mappings:
                reference = link.hub_references[mapping.link_hub_ref_index]
                hub = self.hubs.get(reference.hub_physical_name)
                add(
                    mapping.source_table_identifier,
                    reference.hub_hashkey_alias_in_link
                    or (hub.hub.hashkey_name if hub else None),
                )
        for satellite in self.domain.satellites.values():
            if isinstance(satellite.hashdiff_name, str):
                add(satellite.source_table_identifier, satellite.hashdiff_name)
        return derived

    def _keep_stage_hash_columns(self) -> None:
        """Hash columns of the stages that no entity in TurboVault computes.

        Kept on the table (``kept_hashed_columns``, written into the stage as
        the project has them) when a dbt node TurboVault doesn't generate
        reads them: a Business Vault entity, a model the import left out, the
        project's own models and tests. The others are dropped, reported.
        Recomputed on every import.
        """
        artifacts = self.index.artifacts
        readers: dict[str, list[str]] = {}
        for unique_id, node in artifacts.nodes.items():
            for parent in (node.get("depends_on") or {}).get("nodes") or []:
                readers.setdefault(str(parent), []).append(unique_id)
        derived_by_table = self._derived_hash_columns()
        for stage in self.stages.values():
            derived = derived_by_table.get(stage.identifier, set())
            hashed: dict[str, Any] = {
                **stage.hashkeys,
                **{
                    name: {
                        "is_hashdiff": True,
                        "columns": spec.get("columns") or [],
                        **(
                            {"exclude_columns": True}
                            if spec.get("exclude_columns")
                            else {}
                        ),
                    }
                    for name, spec in stage.hashdiffs.items()
                },
            }
            kept: dict[str, Any] = {}
            used_by: list[str] = []
            dropped: list[str] = []
            for name, spec in hashed.items():
                if name.lower() in derived:
                    continue
                pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
                reader = next(
                    (
                        artifacts.nodes[unique_id]
                        for unique_id in readers.get(stage.model.unique_id, [])
                        if unique_id not in self._mapped
                        and unique_id in artifacts.nodes
                        and _reads(artifacts.nodes[unique_id], pattern)
                    ),
                    None,
                )
                if reader is None:
                    dropped.append(name)
                    continue
                kept[name] = spec
                used_by.append(f"'{name}' ({reader.get('name')})")
            stage.table.kept_hashed_columns = kept
            main = stage.table.multi_active_main_hashkey
            if main and main.lower() not in derived | {k.lower() for k in kept}:
                # Nothing computes the hash key the setting names
                stage.table.multi_active_key = []
                stage.table.multi_active_main_hashkey = ""
                dropped.append("multi_active_config")
            if used_by:
                self._issue(
                    stage.model,
                    "info",
                    Code.DBT_HASH_COLUMNS_KEPT,
                    f"Stage '{stage.model.name}' keeps hash columns no entity in "
                    "TurboVault computes, for the dbt models reading them: "
                    + ", ".join(used_by),
                    parameter="hashed_columns",
                )
            if dropped:
                self._issue(
                    stage.model,
                    "info",
                    Code.DBT_HASH_COLUMNS_DROPPED,
                    f"Stage '{stage.model.name}': "
                    + ", ".join(f"'{name}'" for name in dropped)
                    + " no entity in TurboVault computes and no other dbt model "
                    "reads; the generated stage leaves "
                    + ("it" if len(dropped) == 1 else "them")
                    + " out",
                    parameter="hashed_columns",
                )

    def _plain_value(self, model: DbtModel, parameter: str) -> str | None:
        """A text parameter of the model's call, or None (reported if unresolved)."""
        value = model.call.params.get(parameter) if model.call else None
        if value is None:
            return None
        if is_unresolved(value) or isinstance(value, (dict, list)):
            if not is_unresolved(value):
                self._issue(
                    model,
                    "warning",
                    Code.DBT_VALUE_INVALID,
                    f"{model.name}: '{parameter}' isn't a single value; it is "
                    "not imported",
                    parameter=parameter,
                )
            return None
        return str(value)

    def _stage_values(self, stage: _Stage) -> None:
        """Record source and load date, set on the table (hoisted later)."""
        table = stage.table
        rsrc = self._plain_value(stage.model, "rsrc")
        ldts = self._plain_value(stage.model, "ldts")
        table.record_source_value = rsrc.strip() if rsrc else None
        table.load_date_value = ldts.strip() if ldts else None

    def _stage_options(self, stage: _Stage) -> None:
        params = stage.model.call.params
        table = stage.table
        for option, default in (
            ("include_source_columns", self.config.include_source_columns),
            ("enable_ghost_records", self.config.enable_ghost_records),
        ):
            value = flag(params, "stage", option)
            self._stage_option_values[option].append(value)
            setattr(table, option, CLEAR if value == default else value)
        sequence = self._plain_value(stage.model, "sequence")
        table.sequence_column = sequence or CLEAR
        table.delivery_method = CLEAR

        missing = params.get("missing_columns")
        if isinstance(missing, dict):
            for name, datatype in missing.items():
                column = _find_column(table.columns, str(name))
                if column is None:
                    column = DSourceColumn(name=str(name))
                    _add_column(table.columns, column)
                column.is_missing = True
                column.datatype = str(datatype or "") or column.datatype
        elif missing:
            self._issue(
                stage.model,
                "warning",
                Code.DBT_VALUE_INVALID,
                f"Stage '{stage.model.name}': missing_columns isn't a mapping of "
                "columns to data types; it is not imported",
                parameter="missing_columns",
            )

    def _multi_active(self, stage: _Stage) -> None:
        """The stage's multi_active_config, onto its table.

        The table holds it even when no multi-active satellite of it is
        imported: dbt models outside TurboVault may rely on it.
        """
        table = stage.table
        table.multi_active_key = []
        table.multi_active_main_hashkey = ""
        config = stage.model.call.params.get("multi_active_config")
        if config is None:
            return
        keys = config.get("multi_active_key") if isinstance(config, dict) else None
        main = config.get("main_hashkey_column") if isinstance(config, dict) else None
        keys = [k for k in as_list(keys) if isinstance(k, str) and k]
        if not keys or not isinstance(main, str) or not main:
            self._issue(
                stage.model,
                "warning",
                Code.DBT_VALUE_INVALID,
                f"Stage '{stage.model.name}': multi_active_config needs "
                "multi_active_key and main_hashkey_column; it is not imported",
                parameter="multi_active_config",
            )
            return
        table.multi_active_key = [self._stage_column(stage, key) for key in keys]
        table.multi_active_main_hashkey = main

    def _derived_columns(self, stage: _Stage) -> None:
        table = stage.table
        table.derived_columns = {}
        derived = normalize_derived_columns(
            stage.model.call.params.get("derived_columns")
        )
        for name, spec in derived.items():
            value = spec.get("value")
            if value is None or is_unresolved(value) or isinstance(value, (dict, list)):
                self._issue(
                    stage.model,
                    "warning",
                    Code.DBT_VALUE_INVALID,
                    f"Stage '{stage.model.name}': derived column '{name}' has no "
                    "single value; it is not imported",
                    parameter="derived_columns",
                )
                continue
            table.derived_columns[name.lower()] = DDerivedColumn(
                name=name,
                expression=str(value),
                datatype=str(spec.get("datatype") or "") or None,
            )

    def _prejoins(self, stage: _Stage) -> None:
        entries = normalize_prejoins(stage.model.call.params.get("prejoined_columns"))
        for entry in entries:
            target = self._prejoin_target(stage, entry)
            if target is None:
                continue
            if str(entry.get("join_type") or "left").lower() != "left":
                self._issue(
                    stage.model,
                    "warning",
                    Code.DBT_PARAMETER_UNSUPPORTED,
                    f"Stage '{stage.model.name}': a prejoin uses a "
                    f"{entry['join_type']} join; TurboVault prejoins are left joins",
                    parameter="prejoined_columns",
                )
            prejoin = DPrejoin(
                source_table_identifier=stage.identifier,
                target_table_identifier=target.identifier,
                operator=str(entry.get("operator") or "AND").upper(),
                source_join_columns=[
                    self._column_of(stage.table, c, stage=stage)
                    for c in entry["this_column_name"]
                ],
                target_join_columns=[
                    self._column_of(target, c) for c in entry["ref_column_name"]
                ],
            )
            # Two entries joining the same tables on the same columns are one
            # prejoin (TurboVault keeps one per join); on other columns, two.
            same = next(
                (known for known in self.domain.prejoins if _same_join(known, prejoin)),
                None,
            )
            if same is None:
                self.domain.prejoins.append(prejoin)
            target_prejoin = same or prejoin
            for column, alias in zip(
                entry["extract_columns"], entry["aliases"], strict=False
            ):
                name = self._column_of(target, column)
                taken = next(
                    (
                        e
                        for e in target_prejoin.extraction_columns
                        if e.source_column_name.lower() == name.lower()
                    ),
                    None,
                )
                if taken is not None:
                    if (taken.alias or taken.source_column_name).lower() != (
                        alias.lower()
                    ):
                        self._issue(
                            stage.model,
                            "warning",
                            Code.DBT_PARAMETER_UNSUPPORTED,
                            f"Stage '{stage.model.name}' takes "
                            f"{target.physical_name}.{name} through one join as "
                            f"'{taken.alias or taken.source_column_name}' and as "
                            f"'{alias}'; TurboVault stages it once, as "
                            f"'{taken.alias or taken.source_column_name}'",
                            parameter="prejoined_columns",
                        )
                    continue
                target_prejoin.extraction_columns.append(
                    DPrejoinExtractionColumn(
                        source_column_name=name,
                        alias=alias if alias != column else None,
                    )
                )
                stage.prejoined[alias.lower()] = alias

    def _prejoin_target(
        self, stage: _Stage, entry: dict[str, Any]
    ) -> DSourceTable | None:
        model = stage.model
        if entry.get("ref_model"):
            name = entry["ref_model"]
            name = name.get("__ref__") if isinstance(name, dict) else str(name)
            node = self.index.referable(str(name))
            if node is None:
                self._issue(
                    model,
                    "error",
                    Code.DBT_REFERENCE_UNRESOLVED,
                    f"Stage '{model.name}' prejoins '{name}', which the manifest "
                    "doesn't define; the prejoin is left out",
                    parameter="prejoined_columns",
                )
                return None
            return self._prestage_table(model, node)[1]
        source_name, table_name = entry.get("src_name"), entry.get("src_table")
        node = self.index.source(str(source_name), str(table_name))
        if node is None:
            self._issue(
                model,
                "error",
                Code.DBT_REFERENCE_UNRESOLVED,
                f"Stage '{model.name}' prejoins source('{source_name}', "
                f"'{table_name}'), which the manifest doesn't define; the prejoin "
                "is left out",
                parameter="prejoined_columns",
            )
            return None
        return self._source_table(node)[1]

    # -- columns ----------------------------------------------------------------

    def _column_of(
        self, table: DSourceTable, column: str, *, stage: _Stage | None = None
    ) -> str:
        """A column of a table in the table's spelling; added when unknown.

        With ``stage``, derived and prejoined columns of the stage count too.
        A name in identifier quotes (``[from]``) names the column without
        them (spec D49).
        """
        column = column_name(column)
        key = column.lower()
        if stage is not None:
            if table.derived_columns and key in table.derived_columns:
                return table.derived_columns[key].name
            if key in stage.prejoined:
                return stage.prejoined[key]
        known = _find_column(table.columns, str(column))
        if known is not None:
            return known.name
        _add_column(table.columns, DSourceColumn(name=str(column), is_missing=False))
        self._unknown_columns.setdefault(table.identifier, []).append(str(column))
        return str(column)

    def _stage_column(self, stage: _Stage, column: str) -> str:
        return self._column_of(stage.table, column, stage=stage)

    # -- Hubs -------------------------------------------------------------------

    def _skip_reason(self, sources: list[dict[str, Any]]) -> str:
        """Why an entity none of whose stages resolved is left out."""
        if sources and all(s["name"] in self._skipped_stages for s in sources):
            return "depends_on_skipped"
        return "missing_source_table"

    def _resolve_stages(
        self, model: DbtModel, sources: list[dict[str, Any]]
    ) -> list[tuple[dict[str, Any], _Stage]]:
        """The stages of an entity's source_models; unknown ones are reported."""
        resolved = []
        for source in sources:
            stage = self.stages.get(source["name"])
            if stage is None and source["name"] in self._skipped_stages:
                self._depends_on_skipped(
                    model, f"the stage '{source['name']}'", parameter="source_models"
                )
                continue
            if stage is None:
                self._issue(
                    model,
                    "error",
                    Code.DBT_REFERENCE_UNRESOLVED,
                    f"{model.name} loads from '{source['name']}', which isn't an "
                    "imported stage; that source is left out",
                    parameter="source_models",
                )
                continue
            resolved.append((source, stage))
        return resolved

    def _static_part(
        self, model: DbtModel, stage: _Stage, source: dict[str, Any]
    ) -> None:
        """A source's rsrc_static: the static part of its table's record source."""
        patterns = [str(p) for p in source.get("rsrc_static") or [] if p is not None]
        if not patterns:
            return
        if len(patterns) > 1:
            self._issue(
                model,
                "warning",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"{model.name}: '{source['name']}' has several rsrc_static patterns; "
                f"TurboVault keeps one ('{patterns[0]}')",
                parameter="source_models",
            )
        current = stage.table.static_part_of_record_source
        if current and current != patterns[0]:
            self._issue(
                model,
                "warning",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"{model.name}: rsrc_static '{patterns[0]}' of '{source['name']}' "
                f"differs from another model's ('{current}'); TurboVault keeps one "
                "per table",
                parameter="source_models",
            )
            return
        stage.table.static_part_of_record_source = patterns[0]

    def _map_hub(self, model: DbtModel) -> None:
        call = model.call
        assert call is not None
        reference = call.macro == "ref_hub"
        params = call.params
        key_names = [
            column_name(k)
            for k in as_list(params.get("ref_keys" if reference else "business_keys"))
        ]
        hashkey = None if reference else self._plain_value(model, "hashkey")
        if not key_names or (not reference and not hashkey):
            self._issue(
                model,
                "error",
                Code.DBT_VALUE_INVALID,
                f"Hub '{model.name}' has no "
                + ("ref_keys" if reference else "hashkey or business_keys"),
                parameter="ref_keys" if reference else "business_keys",
            )
            self._skip("hub", model.name, "invalid_configuration", hashkey=hashkey)
            return
        defaults = (
            {"ref_keys": key_names}
            if reference
            else {"hk_column": hashkey, "bk_columns": key_names}
        )
        requested = normalize_source_models(params.get("source_models"), defaults)
        sources = self._resolve_stages(model, requested)
        if not sources:
            self._skip("hub", model.name, self._skip_reason(requested), hashkey=hashkey)
            return

        column_type = "reference_key" if reference else "business_key"
        columns = [
            DHubColumn(name=name, column_type=column_type, sort_order=i + 1)
            for i, name in enumerate(key_names)
        ]
        info = _HubInfo(
            hub=DHub(
                physical_name=model.name,
                hub_type="reference" if reference else "standard",
                hashkey_name=hashkey,
                description=self._description(
                    model.description,
                    f"Standard hub for {model.name}",
                    f"Reference hub for {model.name}",
                ),
                disable_hwm=flag(params, call.macro, "disable_hwm"),
                columns=columns,
            ),
            model=model,
        )
        for position, (source, stage) in enumerate(sources):
            stage_keys = [
                column_name(c)
                for c in as_list(source.get("ref_keys" if reference else "bk_columns"))
            ] or key_names
            if len(stage_keys) != len(key_names):
                self._issue(
                    model,
                    "error",
                    Code.DBT_VALUE_INVALID,
                    f"Hub '{model.name}': '{source['name']}' names "
                    f"{len(stage_keys)} key columns for {len(key_names)} keys; "
                    "that source is left out",
                    parameter="source_models",
                )
                continue
            role = None
            if not reference:
                role = str(source.get("hk_column") or hashkey)
                self._check_hash_inputs(model, stage, role, stage_keys)
            for column, stage_key in zip(columns, stage_keys, strict=True):
                column.source_mappings.append(
                    DHubSourceMapping(
                        source_table_identifier=stage.identifier,
                        source_column_name=self._stage_column(stage, stage_key),
                        is_primary_source=position == 0,
                        stage_hashkey_name=(
                            role if role and role != hashkey else CLEAR
                        ),
                    )
                )
            info.stages[stage.model.name] = role or ""
            self._static_part(model, stage, source)

        for i, name in enumerate(as_list(params.get("additional_columns"))):
            column = DHubColumn(
                name=column_name(name),
                column_type="additional_column",
                sort_order=i + 1,
            )
            for _source, stage in sources:
                column.source_mappings.append(
                    DHubSourceMapping(
                        source_table_identifier=stage.identifier,
                        source_column_name=self._stage_column(stage, str(name)),
                    )
                )
            columns.append(column)

        if not info.stages:
            self._skip("hub", model.name, "missing_source_table", hashkey=hashkey)
            return
        info.hub.effectivity_is_active_alias = CLEAR
        info.hub.effectivity_disable_hwm = False
        info.hub.effectivity_additional_columns = CLEAR
        info.hub.outputs = {}
        self.hubs[model.name] = info
        self.domain.hubs[model.name] = info.hub
        self._models_of[("hub", model.name)] = [model]
        self._track(info.hub.outputs, "hub", model, entity=("hub", model.name))
        self._mapped.add(model.unique_id)

    def _check_hash_inputs(
        self, model: DbtModel, stage: _Stage, hashkey: str, columns: list[str]
    ) -> None:
        """Note a stage hash key computed from other columns than the keys mapped."""
        hashed = stage.hashkey(hashkey)
        if hashed is None:
            self._issue(
                model,
                "warning",
                Code.DBT_HASH_INPUTS_DIFFER,
                f"{model.name}: stage '{stage.model.name}' doesn't compute "
                f"'{hashkey}'; TurboVault computes it from {columns}",
                parameter="source_models",
            )
        elif [c.lower() for c in hashed] != [c.lower() for c in columns]:
            self._issue(
                model,
                "warning",
                Code.DBT_HASH_INPUTS_DIFFER,
                f"{model.name}: stage '{stage.model.name}' computes '{hashkey}' "
                f"from {hashed}; TurboVault computes it from the mapped key "
                f"columns {columns}",
                parameter="source_models",
            )

    # -- Links ------------------------------------------------------------------

    def _map_link(self, model: DbtModel) -> None:
        call = model.call
        assert call is not None
        params = call.params
        non_historized = call.macro == "nh_link"
        link_hashkey = self._plain_value(model, "link_hashkey")
        foreign = [column_name(fk) for fk in as_list(params.get("foreign_hashkeys"))]
        # A non-historized link may have no foreign hash keys: one recording
        # transactions on their own connects no hub, and its hash key hashes
        # columns of its own (imported below as its dependent child keys).
        if not link_hashkey or not (foreign or non_historized):
            self._issue(
                model,
                "error",
                Code.DBT_VALUE_INVALID,
                f"Link '{model.name}' has no link_hashkey or foreign_hashkeys",
                parameter="foreign_hashkeys",
            )
            self._skip(
                "link", model.name, "invalid_configuration", hashkey=link_hashkey
            )
            return
        payload = [column_name(c) for c in as_list(params.get("payload"))]
        defaults = {
            "fk_columns": foreign,
            "link_hk": link_hashkey,
            "payload": payload or None,
        }
        requested = normalize_source_models(params.get("source_models"), defaults)
        sources = self._resolve_stages(model, requested)
        if not sources:
            self._skip(
                "link", model.name, self._skip_reason(requested), hashkey=link_hashkey
            )
            return

        link = DLink(
            physical_name=model.name,
            link_type="non_historized" if non_historized else "standard",
            hashkey_name=link_hashkey,
            description=self._description(
                model.description,
                f"Standard link for {model.name}",
                f"Non-Historized link for {model.name}",
            ),
            create_effectivity_satellite=False,
            disable_hwm=flag(params, call.macro, "disable_hwm"),
            union_strategy=(
                self._plain_value(model, "union_strategy") or CLEAR
                if non_historized
                else CLEAR
            ),
            effectivity_is_active_alias=CLEAR,
            effectivity_disable_hwm=False,
            effectivity_additional_columns=CLEAR,
            outputs={},
        )
        stages = [stage for _source, stage in sources]
        hubs: list[_HubInfo] = []
        # Positions in foreign_hashkeys that reference a Hub. The others are
        # plain columns the link hash key hashes: dependent child keys, which
        # datavault4dbt lists among the foreign hash keys.
        hub_positions: list[int] = []
        key_columns: list[tuple[int, str]] = []
        for position, fk in enumerate(foreign):
            if self._is_key_column(fk, stages, link_hashkey):
                key_columns.append((position, fk))
                continue
            match = self._link_hub(model, fk, stages, hubs)
            if match is None:
                reason = (
                    "depends_on_skipped"
                    if fk.lower() in self._skipped_keys
                    else "missing_reference"
                )
                self._skip("link", model.name, reason, hashkey=link_hashkey)
                return
            hub_info, alias = match
            hubs.append(hub_info)
            hub_positions.append(position)
            link.hub_references.append(
                DLinkHubReference(
                    hub_physical_name=hub_info.hub.physical_name,
                    hub_hashkey_alias_in_link=alias,
                    sort_order=len(hubs),
                )
            )

        # Dependent child keys by lowercased name: (name, stage -> stage column)
        dependent: dict[str, tuple[str, dict[str, str]]] = {
            name.lower(): (name, {}) for _position, name in key_columns
        }
        hashed_only: list[str] = []
        # Per stage: each Hub's key columns as the stage hashes them (None:
        # left out), and the stage's link hash key
        groups: dict[str, list[list[str] | None]] = {}
        link_hks: dict[str, str] = {}
        for source, stage in sources:
            all_fk_columns = [
                str(c) for c in as_list(source.get("fk_columns"))
            ] or foreign
            if len(all_fk_columns) != len(foreign):
                self._issue(
                    model,
                    "error",
                    Code.DBT_VALUE_INVALID,
                    f"Link '{model.name}': '{source['name']}' names "
                    f"{len(all_fk_columns)} foreign hash keys for {len(foreign)}; "
                    "that source is left out",
                    parameter="source_models",
                )
                continue
            fk_columns = [all_fk_columns[position] for position in hub_positions]
            hub_columns: list[str] = []
            stage_groups: list[list[str] | None] = [None] * len(hubs)
            groups[stage.model.name] = stage_groups
            for index, (hub_info, fk_column) in enumerate(
                zip(hubs, fk_columns, strict=True)
            ):
                keys = hub_info.business_keys
                hashed = stage.hashkey(fk_column)
                if hashed is None or len(hashed) != len(keys):
                    self._issue(
                        model,
                        "error",
                        Code.DBT_HASH_INPUTS_DIFFER,
                        f"Link '{model.name}': stage '{stage.model.name}' "
                        + (
                            f"doesn't compute '{fk_column}'"
                            if hashed is None
                            else f"computes '{fk_column}' from {len(hashed)} columns, "
                            f"but hub '{hub_info.hub.physical_name}' has {len(keys)} "
                            "business keys"
                        )
                        + "; the hub's keys from this stage are left out",
                        parameter="foreign_hashkeys",
                    )
                    continue
                stage_groups[index] = []
                for key, column in zip(keys, hashed, strict=True):
                    stage_column = self._stage_column(stage, column)
                    hub_columns.append(stage_column)
                    stage_groups[index].append(stage_column)
                    link.hub_source_mappings.append(
                        DLinkHubSourceMapping(
                            link_hub_ref_index=index,
                            hub_column_name=key.name,
                            source_table_identifier=stage.identifier,
                            source_column_name=stage_column,
                        )
                    )
            link_hk = str(source.get("link_hk") or link_hashkey)
            link_hks[stage.model.name] = link_hk
            if link_hk != link_hashkey:
                self._issue(
                    model,
                    "warning",
                    Code.DBT_PARAMETER_UNSUPPORTED,
                    f"Link '{model.name}': '{source['name']}' loads the link hash key "
                    f"from '{link_hk}'; TurboVault uses '{link_hashkey}' for every "
                    "source",
                    parameter="source_models",
                )
            # The dependent child keys this stage loads: those foreign_hashkeys
            # lists, by its own column names, and any other column the link
            # hash key hashes beyond the hubs' keys.
            used = [c.lower() for c in hub_columns]
            for position, name in key_columns:
                written = all_fk_columns[position]
                hashed = self._hashed_key_column(stage, written, link_hk) or written
                if hashed.lower() != written.lower():
                    # The derived column only renames the hashed column for
                    # the link: the key maps to that column, and generation
                    # writes the rename again (D23)
                    self._link_renames.add((stage.identifier, written.lower()))
                column = self._stage_column(stage, hashed)
                dependent[name.lower()][1][stage.model.name] = column
                used.append(column.lower())
            for column in stage.hashkey(link_hk) or []:
                if column.lower() in used:
                    used.remove(column.lower())
                    continue
                if column.lower() not in dependent:
                    dependent[column.lower()] = (column, {})
                    hashed_only.append(column)
                dependent[column.lower()][1][stage.model.name] = self._stage_column(
                    stage, column
                )
            self._static_part(model, stage, source)

        if hashed_only:
            self._issue(
                model,
                "info",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"Link '{model.name}': its hash key also hashes "
                + ", ".join(f"'{c}'" for c in hashed_only)
                + ", which foreign_hashkeys doesn't list. TurboVault imports them "
                "as dependent child keys, which its generated link also selects",
                parameter="foreign_hashkeys",
            )
        self._link_hash_order(
            model, link, sources, groups, link_hks, list(dependent.values())
        )
        self._link_columns(model, link, sources, list(dependent.values()), payload)
        problem = link_hub_problem(link)
        if problem is not None:
            self._issue(
                model,
                "warning",
                Code.ENTITY_INVALID_CONFIGURATION,
                problem,
                parameter="foreign_hashkeys",
                entity=EntityRef(type="link", name=link.physical_name),
            )
        self.links[model.name] = _LinkInfo(
            link=link, model=model, stages=[stage.model.name for stage in stages]
        )
        self.domain.links[model.name] = link
        self._models_of[("link", model.name)] = [model]
        self._track(link.outputs, "link", model, entity=("link", model.name))
        self._mapped.add(model.unique_id)
        if flag(params, call.macro, "source_is_single_batch"):
            self._single_batch_tables.update(stage.identifier for stage in stages)

    def _link_hash_order(
        self,
        model: DbtModel,
        link: DLink,
        sources: list[tuple[dict[str, Any], _Stage]],
        groups: dict[str, list[list[str] | None]],
        link_hks: dict[str, str],
        dependent: list[tuple[str, dict[str, str]]],
    ) -> None:
        """The link hash key's inputs as the stages compute them.

        TurboVault hashes the Hubs' keys in the link's Hub reference order
        (each Hub's in its column order), then the dependent child keys. Where
        the first stage hashes the Hubs' keys in another order, the references
        take that order (the link's foreign hash keys follow it). Any other
        difference is reported, not copied: the link hash key then changes.
        """
        staged = [stage for _source, stage in sources if stage.model.name in groups]
        if not staged:
            return

        def tail(stage: _Stage) -> list[str]:
            return [
                by_stage[stage.model.name]
                for _name, by_stage in dependent
                if stage.model.name in by_stage
            ]

        def ours(stage: _Stage, order: list[int]) -> list[str]:
            hub_groups = groups[stage.model.name]
            return [c for i in order for c in hub_groups[i] or []] + tail(stage)

        def lowered(columns: list[str]) -> list[str]:
            return [c.lower() for c in columns]

        order = list(range(len(link.hub_references)))
        first = staged[0]
        hashed = first.hashkey(link_hks[first.model.name]) or []
        if hashed and lowered(hashed) != lowered(ours(first, order)):
            found = _hub_order(
                lowered(hashed),
                [None if g is None else lowered(g) for g in groups[first.model.name]],
                lowered(tail(first)),
            )
            if found is not None and found != order:
                order = found
                for rank, index in enumerate(order):
                    link.hub_references[index].sort_order = rank + 1
                hubs = ", ".join(
                    f"'{link.hub_references[i].hub_physical_name}'" for i in order
                )
                self._issue(
                    model,
                    "info",
                    Code.DBT_LINK_HUB_ORDER,
                    f"Link '{model.name}': stage '{first.model.name}' hashes the "
                    f"Hubs' keys into '{link_hks[first.model.name]}' in the order "
                    f"{hubs}; the link's Hub references (and foreign hash keys) "
                    "take that order",
                    parameter="foreign_hashkeys",
                )
        for stage in staged:
            hashed = stage.hashkey(link_hks[stage.model.name]) or []
            expected = ours(stage, order)
            if not hashed or lowered(hashed) == lowered(expected):
                continue
            self._issue(
                model,
                "warning",
                Code.DBT_HASH_INPUTS_DIFFER,
                f"Link '{model.name}': stage '{stage.model.name}' computes "
                f"'{link_hks[stage.model.name]}' from {hashed}; TurboVault hashes "
                f"{expected}: the Hubs' keys in the link's Hub order, then its "
                "dependent child keys. The link hash key changes",
                parameter="foreign_hashkeys",
                suggestion=(
                    "Hash the Hubs' keys one Hub after the other, in the order "
                    "foreign_hashkeys lists them, then the dependent child keys"
                ),
            )

    def _link_columns(
        self,
        model: DbtModel,
        link: DLink,
        sources: list[tuple[dict[str, Any], _Stage]],
        dependent: list[tuple[str, dict[str, str]]],
        payload: list[str],
    ) -> None:
        """Dependent child keys, payload and additional columns of a link."""
        order = 0
        for name, by_stage in dependent:
            order += 1
            link.columns.append(
                DLinkColumn(
                    name=name,
                    column_type="dependent_child_key",
                    sort_order=order,
                    source_mappings=[
                        DLinkSourceMapping(
                            source_table_identifier=stage.identifier,
                            source_column_name=by_stage[stage.model.name],
                        )
                        for _source, stage in sources
                        if stage.model.name in by_stage
                    ],
                )
            )
        additional = [
            str(c) for c in as_list(model.call.params.get("additional_columns"))
        ]
        # A column the link hash key hashes is a dependent child key, also
        # when the payload lists it: one column of a name
        taken = {name.lower() for name, _ in dependent}
        for kind, names in (
            ("payload", payload),
            ("additional_column", additional),
        ):
            for name in names:
                if name.lower() in taken:
                    continue
                taken.add(name.lower())
                order += 1
                column = DLinkColumn(name=name, column_type=kind, sort_order=order)
                for source, stage in sources:
                    stage_name = name
                    if kind == "payload":
                        per_source = [str(c) for c in as_list(source.get("payload"))]
                        if len(per_source) == len(payload):
                            stage_name = per_source[payload.index(name)]
                    column.source_mappings.append(
                        DLinkSourceMapping(
                            source_table_identifier=stage.identifier,
                            source_column_name=self._stage_column(stage, stage_name),
                        )
                    )
                link.columns.append(column)

    def _is_key_column(
        self, foreign_hashkey: str, stages: list[_Stage], link_hashkey: str
    ) -> bool:
        """Whether a foreign hash key is a plain column the link hash key hashes.

        No stage computes it and no Hub has it, but it is an input of the link
        hash key (e.g. a transaction id in a transactional link).
        """
        lowered = foreign_hashkey.lower()
        if any(stage.hashkey(foreign_hashkey) is not None for stage in stages):
            return False
        if any(
            (h.hub.hashkey_name or "").lower() == lowered for h in self.hubs.values()
        ):
            return False
        return any(
            self._hashed_key_column(stage, foreign_hashkey, link_hashkey) is not None
            for stage in stages
        )

    def _hashed_key_column(
        self, stage: _Stage, column: str, link_hashkey: str
    ) -> str | None:
        """The column the link hash key hashes for a dependent child key the
        link selects as ``column``: the column itself, or the one a derived
        column of that name only renames (TurboVault's links name their keys
        so, spec D23). None when it hashes neither."""
        hashed = [c.lower() for c in stage.hashkey(link_hashkey) or []]
        if column.lower() in hashed:
            return column
        derived = (stage.table.derived_columns or {}).get(column.lower())
        renamed = derived.expression.strip() if derived is not None else ""
        if re.fullmatch(r"\w+", renamed) and renamed.lower() in hashed:
            return renamed
        return None

    def _link_hub(
        self,
        model: DbtModel,
        foreign_hashkey: str,
        stages: list[_Stage],
        referenced: list[_HubInfo],
    ) -> tuple[_HubInfo, str] | None:
        """The Hub a foreign hash key references, and the alias it has.

        Matched by the Hub's hash key, else by the link's relationships test
        on the column (``to: ref('customer_h')``), which is the project's own
        word: with one, nothing is guessed. Without, an aliased reference
        (e.g. the second Hub of a self-link) is matched, among the Hubs with
        as many business keys as the stage hashes into it, by a Hub the
        stages load under that hash key, else the Hub the key names (the
        longest name it contains), else the one Hub the link already
        references.
        """
        stage_names = {stage.model.name for stage in stages}
        lowered = foreign_hashkey.lower()
        standard = [h for h in self.hubs.values() if h.hub.hub_type == "standard"]
        named = [h for h in standard if (h.hub.hashkey_name or "").lower() == lowered]
        if len(named) > 1:
            named = [h for h in named if stage_names & set(h.stages)] or named
        if len(named) == 1:
            tested = self._tested_hubs(
                model, foreign_hashkey, [h for h in standard if h is not named[0]]
            )
            width = next(
                (
                    len(hashed)
                    for stage in stages
                    if (hashed := stage.hashkey(foreign_hashkey)) is not None
                ),
                None,
            )
            if len(tested) == 1 and self._test_wins(
                model,
                foreign_hashkey,
                named=named[0].hub.physical_name,
                tested=tested[0],
                width=width,
                what=f"Link '{model.name}': the foreign hash key",
                parameter="foreign_hashkeys",
            ):
                return tested[0], foreign_hashkey
            return named[0], ""
        # A relationships test on the column names the Hub: no guessing
        has_test = bool(self.index.referenced(model.unique_id, foreign_hashkey))
        tested = self._tested_hubs(model, foreign_hashkey, named or standard)
        if len(tested) == 1:
            hub = tested[0]
            aliased = (hub.hub.hashkey_name or "").lower() != lowered
            return hub, foreign_hashkey if aliased else ""
        if not named and not has_test:
            width = next(
                (
                    len(hashed)
                    for stage in stages
                    if (hashed := stage.hashkey(foreign_hashkey)) is not None
                ),
                None,
            )
            # An alias is recognized only where a stage computes it.
            fits = [h for h in standard if len(h.business_keys) == width]
            containing = [
                h for h in fits if entity_base_name(h.hub.physical_name) in lowered
            ]
            longest = max(
                (len(entity_base_name(h.hub.physical_name)) for h in containing),
                default=0,
            )
            for candidates in (
                [
                    h
                    for h in fits
                    if any(
                        role.lower() == lowered
                        for stage, role in h.stages.items()
                        if stage in stage_names
                    )
                ],
                [
                    h
                    for h in containing
                    if len(entity_base_name(h.hub.physical_name)) == longest
                ],
                [h for h in fits if any(h is r for r in referenced)],
            ):
                unique = {id(h): h for h in candidates}
                if len(unique) == 1:
                    return next(iter(unique.values())), foreign_hashkey
        if not named and lowered in self._skipped_keys:
            self._depends_on_skipped(
                model,
                f"the hub '{self._skipped_keys[lowered]}'",
                parameter="foreign_hashkeys",
            )
            return None
        missing = self._missing_hub(model, foreign_hashkey)
        self._issue(
            model,
            "error",
            Code.DBT_LINK_HUB_AMBIGUOUS,
            f"Link '{model.name}': the foreign hash key '{foreign_hashkey}' "
            + (
                missing
                or (
                    "matches several Hubs"
                    if len(named) > 1
                    else "matches no imported Hub"
                )
            )
            + "; the link is left out"
            + self._stage_hint(stages, foreign_hashkey),
            parameter="foreign_hashkeys",
            suggestion=(
                "Name the foreign hash key like the Hub's hash key, or add a "
                "relationships test to the Hub on the link's column, or import "
                "the Hub it references."
            ),
        )
        return None

    def _test_wins(
        self,
        model: DbtModel,
        column: str,
        *,
        named: str | None,
        tested: _HubInfo | _LinkInfo,
        width: int | None,
        what: str,
        parameter: str,
    ) -> bool:
        """Whether a relationships test naming another entity than the column's
        name wins (spec D51): it is the project's word, unless the stage hashes
        another number of columns into it than the tested Hub has business
        keys. Both cases are warned about: the project contradicts itself."""
        target = (
            tested.hub.physical_name
            if isinstance(tested, _HubInfo)
            else tested.link.physical_name
        )
        keys = len(tested.business_keys) if isinstance(tested, _HubInfo) else None
        named_part = (
            f"'{column}' is the hash key name of '{named}', but"
            if named
            else f"no imported Hub or Link has '{column}', and"
        )
        if named and width is not None and keys is not None and width != keys:
            self._issue(
                model,
                "warning",
                Code.DBT_RELATIONSHIPS_TEST_CONTRADICTS,
                f"{what} {named_part} its relationships test references "
                f"'{target}'; the stage hashes {width} column"
                f"{'' if width == 1 else 's'} into it and '{target}' has {keys} "
                f"business key{'' if keys == 1 else 's'}, so it is taken as "
                f"'{named}''s",
                parameter=parameter,
                suggestion="Correct the relationships test or the column's name.",
            )
            return False
        hashkey = (
            tested.hub.hashkey_name
            if isinstance(tested, _HubInfo)
            else tested.link.hashkey_name
        )
        # A satellite has no alias for its parent hash key
        renamed = (
            f"; TurboVault generates the satellite with '{hashkey}' in its place"
            if parameter == "parent_hashkey" and hashkey.lower() != column.lower()
            else ""
        )
        self._issue(
            model,
            "warning",
            Code.DBT_RELATIONSHIPS_TEST_CONTRADICTS,
            f"{what} {named_part} its relationships test references '{target}': "
            f"taken as '{target}''s{renamed}",
            parameter=parameter,
            suggestion=(
                f"Name the column for its Hub or role, not like another Hub's "
                f"hash key (e.g. like '{target}''s '{hashkey}')."
            ),
        )
        return True

    def _stage_hint(self, stages: list[_Stage], column: str) -> str:
        """A guess at the Hub a column holds: a stage hashing the same input
        columns into one Hub's own hash key (spec D51). Only a hint: column
        names are a stage's own."""
        inputs = next(
            (
                [c.lower() for c in hashed]
                for stage in stages
                if (hashed := stage.hashkey(column)) is not None
            ),
            None,
        )
        if not inputs:
            return ""
        hubs = {
            (h.hashkey_name or "").lower(): h
            for h in (info.hub for info in self.hubs.values())
            if h.hub_type == "standard" and h.hashkey_name
        }
        found: dict[str, tuple[str, str, str]] = {}
        for stage in self.stages.values():
            for key, hashed in stage.hashkeys.items():
                hub = hubs.get(key.lower())
                if (
                    hub is not None
                    and key.lower() != column.lower()
                    and [c.lower() for c in hashed] == inputs
                ):
                    found.setdefault(
                        hub.physical_name, (hub.physical_name, stage.model.name, key)
                    )
        if len(found) != 1:
            return ""
        hub_name, stage_name, key = next(iter(found.values()))
        return (
            f". Probably '{hub_name}': the stage '{stage_name}' hashes the same "
            f"columns into '{key}'"
        )

    def _tested_hubs(
        self, model: DbtModel, column: str, candidates: list[_HubInfo]
    ) -> list[_HubInfo]:
        """The candidate Hubs the link's relationships tests on ``column``
        reference."""
        names = {
            self.index.models[target].name
            for target in self.index.referenced(model.unique_id, column)
            if target in self.index.models
        }
        return [hub for hub in candidates if hub.model.name in names]

    def _tested_parents(
        self, model: DbtModel, column: str
    ) -> list[_HubInfo | _LinkInfo]:
        """The imported Hubs and Links a satellite's relationships tests on
        ``column`` reference."""
        names = {
            self.index.models[target].name
            for target in self.index.referenced(model.unique_id, column)
            if target in self.index.models
        }
        return [
            *[h for h in self.hubs.values() if h.model.name in names],
            *[link for link in self.links.values() if link.model.name in names],
        ]

    def _missing_hub(self, model: DbtModel, column: str) -> str | None:
        """Why the model a link's relationships test references on ``column``
        isn't an imported Hub, or None without such a test."""
        targets = self.index.referenced(model.unique_id, column)
        if not targets:
            return None
        target = targets[0]
        referenced = self.index.models.get(target)
        name = referenced.name if referenced else target.split(".")[-1]
        if target in self.index.left_out:
            why = f"it is in the left-out folder '{self.index.left_out[target]}'"
        elif referenced is None:
            why = "it isn't a model of this dbt project"
        elif referenced.macro is None:
            why = "it doesn't use datavault4dbt's hub macro"
        elif referenced.macro not in ("hub",):
            why = f"it is a {referenced.macro}, not a Hub"
        elif ("hub", name) in self.domain.skipped:
            why = f"it was left out ({self.domain.skipped[('hub', name)].reason})"
        else:
            why = "its hash key is another one"
        return (
            f"references '{name}' (relationships test), which isn't imported as "
            f"a Hub: {why}"
        )

    # -- Satellites -------------------------------------------------------------

    def _v1_models(self) -> dict[str, DbtModel]:
        """v1 models by the name of the v0 model each reads."""
        result: dict[str, DbtModel] = {}
        for model in self.index.models_with(*_V1_MACROS):
            v0 = model.call.params.get(_V1_MACROS[model.call.macro])
            if isinstance(v0, dict) and "__ref__" in v0:
                v0 = v0["__ref__"]
            if v0:
                result.setdefault(str(v0), model)
        return result

    def _satellite_parent(
        self, model: DbtModel, stage: _Stage, satellite_type: str
    ) -> tuple[str, str] | None:
        """(parent name, "hub" | "link") of a Satellite, or None (reported)."""
        params = model.call.params
        if satellite_type == "reference":
            keys = [
                column_name(k).lower() for k in as_list(params.get("parent_ref_keys"))
            ]
            candidates = [
                h
                for h in self.hubs.values()
                if h.hub.hub_type == "reference"
                and [c.name.lower() for c in h.business_keys] == keys
            ]
            parameter = "parent_ref_keys"
            wanted = ", ".join(keys)
        else:
            parent = str(params.get("parent_hashkey") or "")
            lowered = parent.lower()
            candidates = [
                *[
                    h
                    for h in self.hubs.values()
                    if (h.hub.hashkey_name or "").lower() == lowered
                ],
                *[
                    link_info
                    for link_info in self.links.values()
                    if link_info.link.hashkey_name.lower() == lowered
                ],
            ]
            tested = self._tested_parents(model, parent)
            if len(tested) == 1 and not any(tested[0] is c for c in candidates):
                hashed = stage.hashkey(parent)
                named = candidates[0] if len(candidates) == 1 else None
                if self._test_wins(
                    model,
                    parent,
                    named=(
                        None
                        if named is None
                        else (
                            named.hub.physical_name
                            if isinstance(named, _HubInfo)
                            else named.link.physical_name
                        )
                    ),
                    tested=tested[0],
                    width=None if hashed is None else len(hashed),
                    what=f"Satellite '{model.name}':",
                    parameter="parent_hashkey",
                ):
                    candidates = list(tested)
            if not candidates:
                role_hubs = [
                    h
                    for h in self.hubs.values()
                    if h.stages.get(stage.model.name, "").lower() == lowered and lowered
                ]
                if len(role_hubs) == 1:
                    self._issue(
                        model,
                        "warning",
                        Code.DBT_PARAMETER_UNSUPPORTED,
                        f"Satellite '{model.name}' hangs on '{parent}', the hash key "
                        f"hub '{role_hubs[0].hub.physical_name}' is loaded under from "
                        "this stage; TurboVault generates it with the hub's own hash "
                        "key",
                        parameter="parent_hashkey",
                    )
                    candidates = role_hubs
            parameter = "parent_hashkey"
            wanted = parent
        if len(candidates) > 1:
            loading = [
                c
                for c in candidates
                if stage.model.name
                in (c.stages if isinstance(c, _HubInfo) else set(c.stages))
            ]
            candidates = loading or candidates
        if len(candidates) != 1:
            self._issue(
                model,
                "error",
                Code.DBT_REFERENCE_UNRESOLVED,
                f"Satellite '{model.name}': "
                + (
                    f"no imported Hub or Link has '{wanted}'"
                    if not candidates
                    else f"several Hubs or Links have '{wanted}'"
                )
                + "; the satellite is left out"
                + (
                    self._stage_hint([stage], wanted)
                    if satellite_type != "reference" and not candidates
                    else ""
                ),
                parameter=parameter,
            )
            return None
        found = candidates[0]
        if isinstance(found, _HubInfo):
            return found.hub.physical_name, "hub"
        return found.link.physical_name, "link"

    def _map_satellite(self, model: DbtModel, v1_by_v0: dict[str, DbtModel]) -> None:
        call = model.call
        assert call is not None
        params = call.params
        satellite_type = _SATELLITE_TYPES[call.macro]
        v1 = v1_by_v0.get(model.name)
        name = self._satellite_name(model.name, v1.name if v1 else None)

        stage_name = params.get("source_model")
        if isinstance(stage_name, dict) and "__ref__" in stage_name:
            stage_name = stage_name["__ref__"]
        stage = self.stages.get(str(stage_name or ""))
        if stage is None and str(stage_name) in self._skipped_stages:
            self._depends_on_skipped(
                model, f"the stage '{stage_name}'", parameter="source_model"
            )
            self._skip_satellite(name, model, v1, "depends_on_skipped")
            return
        if stage is None:
            self._issue(
                model,
                "error",
                Code.DBT_REFERENCE_UNRESOLVED,
                f"Satellite '{model.name}' loads from '{stage_name}', which isn't an "
                "imported stage; the satellite is left out",
                parameter="source_model",
            )
            self._skip_satellite(name, model, v1, "missing_source_table")
            return
        parent_key = str(params.get("parent_hashkey") or "").lower()
        if (
            satellite_type != "reference"
            and parent_key in self._skipped_keys
            and not any(
                (h.hub.hashkey_name or "").lower() == parent_key
                for h in self.hubs.values()
            )
            and not any(
                link.link.hashkey_name.lower() == parent_key
                for link in self.links.values()
            )
        ):
            self._depends_on_skipped(
                model,
                f"'{self._skipped_keys[parent_key]}'",
                parameter="parent_hashkey",
            )
            self._skip_satellite(name, model, v1, "depends_on_skipped")
            return
        parent = self._satellite_parent(model, stage, satellite_type)
        if parent is None:
            self._skip_satellite(name, model, v1, "missing_parent")
            return

        hashdiff_column, hashdiff_alias = (None, None)
        if satellite_type != "non_historized":
            hashdiff_column, hashdiff_alias = normalize_hashdiff(
                params.get("src_hashdiff")
            )
        delta_columns = None
        hashdiff_order: list[str] = []
        hashed: list[str] = []
        if hashdiff_column:
            spec = stage.hashdiffs.get(hashdiff_column) or next(
                (
                    value
                    for key, value in stage.hashdiffs.items()
                    if key.lower() == hashdiff_column.lower()
                ),
                None,
            )
            if spec is not None:
                hashed = [str(c) for c in spec.get("columns") or []]
                hashdiff_order = [c.lower() for c in hashed]
                delta_columns = set(hashdiff_order)

        columns: list[DSatelliteColumn] = []
        yaml_columns = model.yaml_columns()
        ma_keys = (
            [column_name(k) for k in as_list(params.get("src_ma_key"))]
            if satellite_type == "multi_active"
            else []
        )
        entries = [
            {"column": k, "alias": k, "quoting": "", "ma": True} for k in ma_keys
        ] + [
            {**entry, "ma": False}
            for entry in normalize_payload(params.get("src_payload"))
        ]
        entries = _in_hashdiff_order(entries, hashdiff_order) if ma_keys else entries
        if delta_columns is not None and not any(
            str(entry["column"]).lower() in delta_columns
            or str(entry["alias"]).lower() in delta_columns
            for entry in entries
            if not entry["ma"]
        ):
            # The stage's hash diff hashes none of the payload: it says nothing
            # about which columns detect changes, so all do (reported below)
            delta_columns = None
        for position, entry in enumerate(entries):
            column = self._stage_column(stage, entry["column"])
            alias = entry["alias"]
            docs = yaml_columns.get(alias.lower()) or {}
            columns.append(
                DSatelliteColumn(
                    source_column_name=column,
                    target_column_name=alias if alias != entry["column"] else None,
                    description=self._description(
                        docs.get("description"),
                        "Payload column",
                        "Payload column (multi-active key)",
                    ),
                    is_multi_active_key=entry["ma"],
                    # Non-historized satellites have no hash diff
                    include_in_delta_detection=satellite_type != "non_historized"
                    and (
                        delta_columns is None
                        or entry["ma"]
                        or column.lower() in delta_columns
                        or alias.lower() in delta_columns
                    ),
                    sort_order=position + 1,
                    hashdiff_sort_order=CLEAR,
                    # Only sat_v0 writes its payload as given: the other
                    # macros quote names themselves (spec D49)
                    payload_quoting=(
                        entry["quoting"] if satellite_type == "standard" else ""
                    ),
                )
            )
        if hashed and satellite_type != "non_historized":
            self._hashdiff_inputs(model, stage, str(hashdiff_column), columns, hashed)

        satellite = DSatellite(
            physical_name=name,
            satellite_type=satellite_type,  # type: ignore[arg-type]
            parent_entity_name=parent[0],
            parent_entity_type=parent[1],  # type: ignore[arg-type]
            source_table_identifier=stage.identifier,
            description=self._description(
                model.description,
                *(
                    f"{kind} satellite for {parent[0]}"
                    for kind in _SATELLITE_DESCRIPTION_KINDS
                ),
            ),
            hashdiff_name=hashdiff_column or CLEAR,
            hashdiff_alias=hashdiff_alias or CLEAR,
            disable_hwm=flag(params, model.macro or "", "disable_hwm"),
            columns=columns,
            outputs={},
        )
        self._v1_options(satellite, model, v1)
        derived_v0 = satellite_pattern(self.config.satellite_v0_naming, name)
        if derived_v0 != model.name:
            satellite.outputs["satellite_v0"] = DModelOutput(
                kind="satellite_v0", model_name=model.name
            )
        if v1 is not None:
            self._mapped.add(v1.unique_id)
            derived_v1 = satellite_pattern(self.config.satellite_v1_naming, name)
            if derived_v1 != v1.name:
                satellite.outputs["satellite_v1"] = DModelOutput(
                    kind="satellite_v1", model_name=v1.name
                )
        if name in self.domain.satellites:
            self._issue(
                model,
                "error",
                Code.DBT_VALUE_INVALID,
                f"Satellite '{model.name}' gets the name '{name}', which another "
                "satellite has; it is left out",
            )
            return
        self._parent_loads_from(
            model, stage, parent, column=str(params.get("parent_hashkey") or "")
        )
        self.domain.satellites[name] = satellite
        self._sats_by_model[model.name] = name
        self._models_of[("satellite", name)] = [model]
        self._track(
            satellite.outputs, "satellite_v0", model, entity=("satellite", name)
        )
        if v1 is not None:
            self._sats_by_model[v1.name] = name
            self._models_of[("satellite", name)].append(v1)
            self._track(
                satellite.outputs,
                "satellite_v1",
                v1,
                entity=("satellite", name),
                follows=model,
            )
        self._mapped.add(model.unique_id)
        if flag(params, model.macro or "", "source_is_single_batch"):
            self._single_batch_tables.add(stage.identifier)

    def _parent_loads_from(
        self,
        model: DbtModel,
        stage: _Stage,
        parent: tuple[str, str],
        *,
        column: str = "",
    ) -> None:
        """A satellite's parent Hub loads from the satellite's stage too.

        TurboVault computes a stage's hash keys for the Hubs and Links loading
        from it. A satellite whose Hub loads from other stages only would find
        no parent hash key in its stage (the dbt project's stage computes it
        just for the satellite). So the Hub gets the stage as one more source,
        its keys mapped as the stage hashes them into the Hub's hash key: the
        Hub then also loads the keys of that table.
        """
        name, kind = parent
        if kind == "link":
            link = self.links.get(name)
            if link is not None and stage.model.name not in link.stages:
                self._issue(
                    model,
                    "warning",
                    Code.DBT_HASH_INPUTS_DIFFER,
                    f"Satellite '{model.name}' loads from stage "
                    f"'{stage.model.name}', which its Link '{name}' doesn't load "
                    "from: TurboVault's stage won't compute the link hash key",
                    parameter="parent_hashkey",
                    suggestion=f"Load the link '{name}' from that stage too",
                )
            return
        hub = self.hubs.get(name)
        if hub is None or stage.model.name in hub.stages:
            return
        hashkey = str(hub.hub.hashkey_name or "")
        hashed = stage.hashkey(hashkey) if hashkey else None
        if hashed is None and column:
            # The satellite's own name for it (a role, spec D51)
            hashed = stage.hashkey(column)
            hashkey = column if hashed is not None else hashkey
        keys = hub.business_keys
        if hashed is None or len(hashed) != len(keys):
            self._issue(
                model,
                "warning",
                Code.DBT_HASH_INPUTS_DIFFER,
                f"Satellite '{model.name}' loads from stage '{stage.model.name}', "
                f"which its Hub '{name}' doesn't load from, and the stage "
                + (
                    f"doesn't compute '{hashkey}'"
                    if hashed is None
                    else f"hashes {len(hashed)} columns into '{hashkey}' for "
                    f"{len(keys)} business keys"
                )
                + ": TurboVault's stage won't compute the parent hash key",
                parameter="parent_hashkey",
            )
            return
        for key, column in zip(keys, hashed, strict=True):
            key.source_mappings.append(
                DHubSourceMapping(
                    source_table_identifier=stage.identifier,
                    source_column_name=self._stage_column(stage, column),
                    stage_hashkey_name=CLEAR,
                )
            )
        hub.stages[stage.model.name] = ""
        self._issue(
            model,
            "info",
            Code.DBT_HUB_SOURCE_ADDED,
            f"Satellite '{model.name}' loads from stage '{stage.model.name}', "
            f"which its Hub '{name}' doesn't load from in the dbt project. "
            f"TurboVault computes a stage's hash keys for the Hubs loading from "
            f"it, so '{name}' loads from that stage too (its keys as the stage "
            f"hashes them into '{hashkey}')",
            parameter="parent_hashkey",
            entity=EntityRef(type="hub", name=name),
        )

    def _hashdiff_inputs(
        self,
        model: DbtModel,
        stage: _Stage,
        hashdiff: str,
        columns: list[DSatelliteColumn],
        hashed: list[str],
    ) -> None:
        """The satellite's hash diff as the stage computes it.

        TurboVault hashes the satellite's columns in delta detection. Where the
        stage hashes them in another order, each gets its position
        (``hashdiff_sort_order``): the order is part of the hash value. Where
        the stage hashes other columns, that's reported, not copied: the
        satellite's columns are the hash diff's inputs (usually a slip in the
        dbt project), so the hash diff changes.
        """
        lowered = [c.lower() for c in hashed]

        def name(column: DSatelliteColumn) -> str:
            for candidate in (column.target_column_name, column.source_column_name):
                if candidate and candidate.lower() in lowered:
                    return candidate.lower()
            return str(column.target_column_name or column.source_column_name).lower()

        delta = [c for c in columns if c.include_in_delta_detection]
        ours = [name(c) for c in delta]
        extra = [c for c, low in zip(hashed, lowered, strict=True) if low not in ours]
        missing = [
            c.target_column_name or c.source_column_name
            for c, low in zip(delta, ours, strict=True)
            if low not in lowered
        ]
        if extra or missing:
            found = []
            if extra:
                found.append(
                    "also hashes "
                    + ", ".join(f"'{c}'" for c in extra)
                    + ", which the satellite doesn't carry"
                )
            if missing:
                found.append("doesn't hash " + ", ".join(f"'{c}'" for c in missing))
            self._issue(
                model,
                "warning",
                Code.DBT_HASH_INPUTS_DIFFER,
                f"Satellite '{model.name}': stage '{stage.model.name}' "
                f"{' and '.join(found)} in the hash diff '{hashdiff}'. TurboVault "
                "hashes the satellite's columns, so the hash diff changes and the "
                "next load adds a new version of every key",
                parameter="src_hashdiff",
                suggestion=(
                    "Usually a slip in the dbt project: hash the satellite's "
                    "payload columns, or add the columns to its payload"
                ),
            )
            return
        positions = [lowered.index(low) for low in ours]
        if positions == sorted(positions):
            return
        for rank, index in enumerate(
            sorted(range(len(delta)), key=positions.__getitem__)
        ):
            delta[index].hashdiff_sort_order = rank + 1

    def _skip_satellite(
        self, name: str, v0: DbtModel, v1: DbtModel | None, reason: str
    ) -> None:
        self._skip("satellite", name, reason)
        self._skipped_sat_models.add(v0.name)
        if v1 is not None:
            self._skipped_sat_models.add(v1.name)

    def _satellite_name(self, v0_name: str, v1_name: str | None) -> str:
        """A Satellite's name: what the v0 (else v1) naming pattern makes of
        its model's name, else the v0 model's name."""
        for pattern, model_name in (
            (self.config.satellite_v0_naming, v0_name),
            (self.config.satellite_v1_naming, v1_name),
        ):
            if not model_name:
                continue
            values = invert_pattern(pattern, model_name)
            if values:
                name = values.get("satellite_name") or values.get("entity_name")
                if name:
                    return name
        return v0_name

    def _v1_options(
        self, satellite: DSatellite, v0: DbtModel, v1: DbtModel | None
    ) -> None:
        project_default = self.config.generate_satellite_v1_views
        has_v1 = v1 is not None
        if satellite.satellite_type == "non_historized":
            satellite.create_v1_view = CLEAR
        else:
            satellite.create_v1_view = CLEAR if has_v1 == project_default else has_v1
        if v1 is None:
            satellite.v1_ledts_alias = CLEAR
            satellite.v1_add_is_current_flag = True
            satellite.v1_include_payload = True
            return
        params = v1.call.params
        ledts = self._plain_value(v1, "ledts_alias")
        satellite.v1_ledts_alias = ledts or CLEAR
        satellite.v1_add_is_current_flag = flag(
            params, v1.call.macro, "add_is_current_flag"
        )
        satellite.v1_include_payload = flag(params, v1.call.macro, "include_payload")
        hashdiff = self._plain_value(v1, "hashdiff")
        expected = satellite.hashdiff_alias
        expected = satellite.hashdiff_name if expected is CLEAR else expected
        if (
            hashdiff
            and expected not in (CLEAR, None)
            and hashdiff.lower() != str(expected).lower()
        ):
            self._issue(
                v1,
                "warning",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"v1 view '{v1.name}' reads the hash diff '{hashdiff}', but "
                f"'{v0.name}' writes '{expected}'; TurboVault uses '{expected}'",
                parameter="hashdiff",
            )

    # -- effectivity and record-tracking Satellites ------------------------------

    def _tracked(
        self, model: DbtModel, parameter: str = "tracked_hashkey"
    ) -> _HubInfo | _LinkInfo | None:
        tracked = str(model.call.params.get(parameter) or "").lower()
        candidates = [
            *[
                h
                for h in self.hubs.values()
                if (h.hub.hashkey_name or "").lower() == tracked
            ],
            *[
                link_info
                for link_info in self.links.values()
                if link_info.link.hashkey_name.lower() == tracked
            ],
        ]
        if len(candidates) != 1:
            self._issue(
                model,
                "error",
                Code.DBT_REFERENCE_UNRESOLVED,
                f"'{model.name}' tracks '{model.call.params.get(parameter)}', which "
                + ("no" if not candidates else "more than one")
                + " imported Hub or Link has; it is left out",
                parameter=parameter,
            )
            return None
        return candidates[0]

    def _claim_flag_satellite(
        self, model: DbtModel, kind: str, parent: _HubInfo | _LinkInfo
    ) -> bool:
        """Whether ``model`` is its parent's first satellite of this kind.

        TurboVault generates one effectivity and one record-tracking satellite
        per hub or link, from a flag and with one set of settings. A second one
        is reported and not imported. Either way a PIT reading it is told that
        it isn't a satellite of its own (``_map_pit``).
        """
        entity = parent.hub if isinstance(parent, _HubInfo) else parent.link
        entity_type = "hub" if isinstance(parent, _HubInfo) else "link"
        self._flag_satellites[model.name.lower()] = (
            kind,
            entity_type,
            entity.physical_name,
        )
        first = self._flag_satellite_models.setdefault(
            (kind, entity_type, entity.physical_name), model.name
        )
        if first == model.name:
            return True
        self._issue(
            model,
            "warning",
            Code.ENTITY_IMPORTED_DIFFERENTLY,
            f"'{model.name}' is a second {kind} satellite of {entity_type} "
            f"'{entity.physical_name}': TurboVault generates one per hub or link, "
            f"with the settings of '{first}'. '{model.name}' is not imported",
            parameter="tracked_hashkey",
            entity=EntityRef(type=entity_type, name=entity.physical_name),  # type: ignore[arg-type]
            suggestion=f"Keep one {kind} satellite per hub or link.",
        )
        self._mapped.add(model.unique_id)
        return False

    def _map_effectivity_satellite(self, model: DbtModel) -> None:
        parent = self._tracked(model)
        if parent is None or not self._claim_flag_satellite(
            model, "effectivity", parent
        ):
            return
        params = model.call.params
        entity = parent.hub if isinstance(parent, _HubInfo) else parent.link
        entity.create_effectivity_satellite = True
        entity.effectivity_is_active_alias = (
            self._plain_value(model, "is_active_alias") or CLEAR
        )
        entity.effectivity_disable_hwm = flag(params, "eff_sat_v0", "disable_hwm")
        entity.effectivity_additional_columns = [
            column_name(c) for c in as_list(params.get("additional_columns"))
        ] or CLEAR
        derived = satellite_pattern(
            self.config.effectivity_satellite_naming,
            entity_base_name(entity.physical_name),
        )
        if derived != model.name:
            entity.outputs["effectivity_satellite"] = DModelOutput(
                kind="effectivity_satellite", model_name=model.name
            )
        stage_name = params.get("source_model")
        if isinstance(stage_name, dict):
            stage_name = stage_name.get("__ref__")
        stages = list(parent.stages) if isinstance(parent, _HubInfo) else parent.stages
        if stages and str(stage_name) != stages[0]:
            self._issue(
                model,
                "warning",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"Effectivity satellite '{model.name}' reads '{stage_name}'; "
                f"TurboVault generates it from '{stages[0]}', the first stage of "
                f"'{entity.physical_name}'",
                parameter="source_model",
            )
        stage = self.stages.get(str(stage_name))
        if stage is not None and flag(params, "eff_sat_v0", "source_is_single_batch"):
            self._single_batch_tables.add(stage.identifier)
        self._track(
            entity.outputs,
            "effectivity_satellite",
            model,
            entity=(
                "hub" if isinstance(parent, _HubInfo) else "link",
                entity.physical_name,
            ),
            follows=parent.model,
        )
        self._mapped.add(model.unique_id)

    def _map_record_tracking_satellite(self, model: DbtModel) -> None:
        parent = self._tracked(model)
        if parent is None or not self._claim_flag_satellite(
            model, "record-tracking", parent
        ):
            return
        entity = parent.hub if isinstance(parent, _HubInfo) else parent.link
        entity.create_record_tracking_satellite = True
        derived = satellite_pattern(
            self.config.record_tracking_satellite_naming,
            entity_base_name(entity.physical_name),
        )
        if derived != model.name:
            entity.outputs["record_tracking_satellite"] = DModelOutput(
                kind="record_tracking_satellite", model_name=model.name
            )
        sources = normalize_source_models(model.call.params.get("source_models"))
        read = {source["name"] for source in sources}
        loaded = set(parent.stages)
        if read != loaded:
            self._issue(
                model,
                "warning",
                Code.DBT_PARAMETER_UNSUPPORTED,
                f"Record-tracking satellite '{model.name}' reads "
                f"{sorted(read)}; TurboVault generates it from the stages "
                f"'{entity.physical_name}' loads from: {sorted(loaded)}",
                parameter="source_models",
            )
        self._track(
            entity.outputs,
            "record_tracking_satellite",
            model,
            entity=(
                "hub" if isinstance(parent, _HubInfo) else "link",
                entity.physical_name,
            ),
            follows=parent.model,
        )
        self._mapped.add(model.unique_id)

    # -- groups -----------------------------------------------------------------

    def _assign_groups(self) -> None:
        """Groups (subject areas) from the models' folders and tags (§7.6).

        TurboVault places a model in its layer folder per group and tags it
        with the group: the group folder, spelled like the tag that matches
        it. Otherwise one tag that isn't a default tag of the model.
        """
        tagged: dict[tuple[str, str], str] = {}
        folders: dict[tuple[str, str], str] = {}
        for key, models in self._models_of.items():
            for model in models:
                macro = model.macro or ""
                candidates = (
                    group_candidates(macro, model_tags(model.node))
                    if macro in GROUP_TAGGED
                    else []
                )
                folder = group_folder(model.path)
                if folder:
                    spelled = next(
                        (t for t in candidates if t.lower() == folder.lower()), None
                    )
                    if spelled:
                        tagged[key] = spelled
                        break
                    folders.setdefault(key, folder)
                elif in_layer_folder(model.path):
                    continue  # TurboVault's layer folder itself: no group
                elif len(candidates) == 1:
                    tagged.setdefault(key, candidates[0])
        if not tagged and not folders:
            # Neither tags nor TurboVault's folders: the project's own subject
            # folders, if it has them
            folders = self._subject_folders()
        spellings = {group.lower(): group for group in tagged.values()}
        entities = {
            "hub": self.domain.hubs,
            "link": self.domain.links,
            "satellite": self.domain.satellites,
            "pit": self.domain.pits,
            "reference_table": self.domain.reference_tables,
        }
        for key in self._models_of:
            group = tagged.get(key)
            if group is None and key in folders:
                group = spellings.get(folders[key].lower(), folders[key])
            entity = entities.get(key[0], {}).get(key[1])
            if group and entity is not None:
                entity.group_name = group
                self.domain.groups.add(group)

    def _subject_folders(self) -> dict[tuple[str, str], str]:
        """Groups from the project's subject folders (spec D28).

        Below the folder all Hubs, Links and Satellites share (at least
        ``models/<layer>``), an entity's subject folder is the first one not
        named after a kind of model: ``models/rdv/customer/`` or, below kind
        folders, ``models/rdv/hubs/customer/``. Most of these hold entities
        of several kinds (counting a name in every kind folder): a subject
        area each, not a kind of model. Every entity in one is in its group.
        """
        core = {
            key: PurePosixPath(models[0].path).parent.parts
            for key, models in self._models_of.items()
            if key[0] in ("hub", "link", "satellite") and models and models[0].path
        }
        if len(core) < 2:
            return {}
        prefix = []
        for parts in zip(*core.values(), strict=False):
            if len(set(parts)) > 1:
                break
            prefix.append(parts[0])
        depth = len(prefix)
        if depth < 2:
            return {}

        def subject(parts: tuple[str, ...]) -> str | None:
            if list(parts[:depth]) != prefix:
                return None
            return next(
                (part for part in parts[depth:] if not is_kind_folder(part)), None
            )

        kinds: dict[str, set[str]] = {}
        for key, parts in core.items():
            name = subject(parts)
            if name is not None:
                kinds.setdefault(name, set()).add(key[0])
        subjects = {name for name, found in kinds.items() if len(found) > 1}
        if len(kinds) < 2 or len(subjects) * 2 < len(kinds):
            return {}
        groups: dict[tuple[str, str], str] = {}
        for key, models in self._models_of.items():
            for model in models:
                name = subject(PurePosixPath(model.path).parent.parts)
                if name is not None:
                    groups[key] = name
                    break
        return groups

    # -- tables -----------------------------------------------------------------

    def _finish_tables(self) -> None:
        """Delivery methods, inherited values, and columns nobody described.

        Values are stored relative to the project's settings: a table's
        delivery method where it differs from the project's, its record
        source, load date and static part where they differ from what it
        inherits (spec D28).
        """
        self._drop_link_renames()
        self._finish_tables_without_stage()
        self._value_samples = {
            attribute: [
                (
                    {
                        "source_system": system.name,
                        "source_table": table.physical_name,
                    },
                    (
                        value
                        if isinstance(value := getattr(table, attribute), str) and value
                        else None
                    ),
                )
                for system in self.domain.source_systems.values()
                for table in system.tables.values()
                if table.generate_stage
            ]
            for attribute in (
                "record_source_value",
                "load_date_value",
                "static_part_of_record_source",
            )
        }
        for system in self.domain.source_systems.values():
            tables = [t for t in system.tables.values() if t.generate_stage]
            for table in tables:
                method = (
                    "single_batch"
                    if table.identifier in self._single_batch_tables
                    else "multi_batch"
                )
                table.delivery_method = (
                    CLEAR if method == self.config.delivery_method else method
                )
            self._hoist(system, tables, "record_source_value", self._default_rsrc)
            self._hoist(system, tables, "load_date_value", self._default_ldts)
            self._hoist(
                system, tables, "static_part_of_record_source", self._default_static
            )
        for identifier, columns in self._unknown_columns.items():
            system_name, _, table_name = identifier.partition("|")
            self._issue(
                None,
                "warning",
                Code.DBT_COLUMN_UNKNOWN,
                f"Table '{table_name}' of '{system_name}': "
                + ", ".join(sorted(set(columns)))
                + " aren't in the catalog or the YAML; they are created without "
                "a data type",
                entity=EntityRef(type="source_table", name=table_name),
                suggestion="Provide catalog.json, or describe the columns in YAML.",
            )

    def _finish_tables_without_stage(self) -> None:
        """The tables no stage of the project reads get none (spec D37).

        They are only declared in sources.yml; what a stage would take from
        them (record source, load date, delivery method) inherits.
        """
        names: list[str] = []
        seen: set[int] = set()
        for system in self.domain.source_systems.values():
            for table in system.tables.values():
                if id(table) in seen or table.generate_stage is not None:
                    continue
                seen.add(id(table))
                table.generate_stage = False
                table.record_source_value = CLEAR
                table.static_part_of_record_source = CLEAR
                table.load_date_value = CLEAR
                table.delivery_method = CLEAR
                names.append(f"{system.name}.{table.physical_name}")
        if not names:
            return
        many = len(names) != 1
        self._issue(
            None,
            "info",
            Code.DBT_SOURCES_WITHOUT_STAGE,
            f"{len(names)} source table{'s' if many else ''} without a stage in the "
            f"dbt project {'are' if many else 'is'} imported without one, so "
            "sources.yml keeps declaring "
            f"{'them' if many else 'it'}: "
            + ", ".join(sorted(names)[:10])
            + (", ..." if len(names) > 10 else ""),
            suggestion=(
                "Pre-stages, prejoins or other models of the project read them. "
                "Turn a table's stage on to load the Data Vault from it."
            ),
        )

    def _drop_link_renames(self) -> None:
        """Drop the derived columns that only rename a link's dependent child
        key (D23) and nothing else uses: generation writes them from the link."""
        if not self._link_renames:
            return
        used: set[tuple[str, str]] = set()
        for hub in self.domain.hubs.values():
            for hub_column in hub.columns:
                used.update(
                    (m.source_table_identifier, m.source_column_name.lower())
                    for m in hub_column.source_mappings
                )
        for link in self.domain.links.values():
            used.update(
                (m.source_table_identifier, m.source_column_name.lower())
                for m in link.hub_source_mappings
            )
            for link_column in link.columns:
                used.update(
                    (m.source_table_identifier, m.source_column_name.lower())
                    for m in link_column.source_mappings
                )
        for satellite in self.domain.satellites.values():
            used.update(
                (satellite.source_table_identifier, c.source_column_name.lower())
                for c in satellite.columns
            )
        for identifier, name in self._link_renames - used:
            for system in self.domain.source_systems.values():
                table = system.tables.get(identifier)
                if table is not None and table.derived_columns:
                    table.derived_columns.pop(name, None)

    def _default_rsrc(self, system: DSourceSystem, table: DSourceTable) -> str:
        value = self.config.default_record_source_value or f"!{system.name}"
        return fill_placeholders(
            value, source_system_name=system.name, source_table_name=table.physical_name
        )

    def _default_ldts(self, system: DSourceSystem, table: DSourceTable) -> str:
        value = self.config.default_load_date_value or DEFAULT_LOAD_DATE
        return fill_placeholders(
            value, source_system_name=system.name, source_table_name=table.physical_name
        )

    def _default_static(self, system: DSourceSystem, table: DSourceTable) -> str | None:
        value = self.config.default_static_part_of_record_source
        if not value:
            return None
        return fill_placeholders(
            value, source_system_name=system.name, source_table_name=table.physical_name
        )

    @staticmethod
    def _hoist(
        system: DSourceSystem,
        tables: list[DSourceTable],
        attribute: str,
        default: Any,
    ) -> None:
        """Set a value the tables share on their system; drop inherited ones.

        A table's value equal to what it inherits (the project's, else the
        engine's) isn't stored, so the project's setting keeps applying.
        """
        values = [getattr(table, attribute) for table in tables]
        stage_tables = [t for t, v in zip(tables, values, strict=True) if v]
        if not stage_tables:
            setattr(system, attribute, CLEAR)
            for table in tables:
                setattr(table, attribute, CLEAR)
            return
        shared = {getattr(t, attribute) for t in stage_tables}
        if len(shared) == 1 and len(stage_tables) == len(tables):
            value = shared.pop()
            inherited = default is not None and all(
                value == default(system, t) for t in tables
            )
            setattr(system, attribute, CLEAR if inherited else value)
            for table in tables:
                setattr(table, attribute, CLEAR)
            return
        setattr(system, attribute, CLEAR)
        for table in tables:
            value = getattr(table, attribute)
            if not value or (default is not None and value == default(system, table)):
                setattr(table, attribute, CLEAR)

    # -- report -----------------------------------------------------------------

    def _report_unmapped(self) -> None:
        self._report_left_out()
        among = self._among_the_vault()
        first_macro = _first_macro_call(self.index.artifacts.project_macros())
        by_macro: dict[str, list[DbtModel]] = {}
        for model in self.index.models.values():
            if model.unique_id in self._mapped or model.call is not None:
                continue
            if model.unique_id in self.index.left_out:
                continue  # reported per folder
            if model.reported:
                continue  # render failed, macro unsupported
            where = among.get(model.unique_id)
            macro = first_macro(str(model.node.get("raw_code") or ""))
            # One note per project macro (spec D50): the project's own version
            # of a datavault4dbt macro wherever it's called, another macro
            # among the Data Vault models
            if macro is not None and (macro in ENTITY_MACROS or where is not None):
                by_macro.setdefault(macro, []).append(model)
                continue
            if where is not None:
                self._issue(
                    model,
                    "warning",
                    Code.DBT_ENTITY_NOT_DATAVAULT4DBT,
                    f"Model '{model.name}' {where} but uses no datavault4dbt "
                    "macro: it isn't imported and stays in the dbt project",
                    suggestion=(
                        "Build it with datavault4dbt's macros to import it, or "
                        "keep maintaining it in the dbt project."
                    ),
                )
                continue
            self._issue(
                model,
                "info",
                Code.DBT_MODEL_NOT_MAPPED,
                f"Model '{model.name}' has no Data Vault call TurboVault maps: it "
                "stays in the dbt project",
            )
        self._report_by_macro(by_macro)
        for model in self.index.models.values():
            if model.call is None or model.unique_id in self._mapped:
                continue
            if model.call.macro in _V1_MACROS:
                self._issue(
                    model,
                    "info",
                    Code.DBT_MODEL_NOT_MAPPED,
                    f"v1 view '{model.name}' reads no imported satellite: it stays "
                    "in the dbt project",
                )
