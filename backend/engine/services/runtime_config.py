"""
Runtime configuration for embeddable TurboVault Engine workflows.

The CLI persists project preferences in ``config.yml``.  Studio stores the same
kind of preferences in its own SaaS models.  This module provides a small,
framework-neutral shape that both callers can pass into Engine services.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from engine.models import Project
    from engine.services.config_schema import TurboVaultConfig


@dataclass(frozen=True)
class EngineRuntimeConfig:
    """Project-level settings needed by Engine import/export/generation services."""

    project_name: str | None = None
    project_description: str | None = None

    # Layer schemas. None: no custom schema (dbt models build into the
    # target's schema; SQLMesh falls back to the layer's name, get_schema).
    stage_schema: str | None = "stage"
    stage_database: str | None = None
    rdv_schema: str | None = "rdv"
    rdv_database: str | None = None
    bdv_schema: str | None = "bdv"
    bdv_database: str | None = None

    hashdiff_naming: str = "hd_[[ satellite_name ]]"
    hashkey_naming: str = "hk_[[ entity_name ]]"
    satellite_v0_naming: str = "[[ satellite_name ]]_v0"
    satellite_v1_naming: str = "[[ satellite_name ]]_v1"
    record_tracking_satellite_naming: str = "[[ satellite_name ]]_ts"
    effectivity_satellite_naming: str = "[[ satellite_name ]]_es"
    # Stage and pre-stage model names. [[ source_system ]] is the source
    # system's dbt name (lowercase, spaces as _), [[ source_table ]] the
    # table's physical name in lowercase.
    stage_naming: str = "stg__[[ source_system ]]__[[ source_table ]]"
    prestage_naming: str = "pstg__[[ source_system ]]__[[ source_table ]]"

    # Record source / load date of source tables that set none and whose
    # source system sets none either (see engine.services.source_values).
    default_record_source_value: str | None = None
    default_static_part_of_record_source: str | None = None
    default_load_date_value: str | None = None

    # Stage options of source tables (and systems) that set none: whether the
    # stage passes all source columns on, and whether it adds ghost records.
    include_source_columns: bool = True
    enable_ghost_records: bool = True

    # Where generated models go (spec D27): folder patterns per layer and kind
    # of model, over TurboVault's layout (generation.folder_config's
    # DEFAULT_FOLDERS). use_model_folders off: models go to these folders, not
    # to the ones stored for them, and keep their original folders' settings.
    folders: dict[str, str] = field(default_factory=dict, hash=False)
    use_model_folders: bool = True

    # Whether generated models carry TurboVault's default tags (hub,
    # raw_vault, the group, ...). A model's stored tags are added either way
    # (spec D26); dbt project imports suggest turning it off.
    add_default_tags: bool = True

    # Delivery method (issue #468): with the switch on, models loading only
    # single-batch sources use datavault4dbt's single-batch logic
    # (source_is_single_batch). Tables and systems that set no delivery
    # method use the project's.
    use_delivery_method: bool = False
    delivery_method: str = "multi_batch"

    dbt_project_name: str | None = None
    create_zip: bool = False
    export_sources: bool = True
    generate_tests: bool = True
    generate_dbml: bool = False
    generate_satellite_v1_views: bool = True

    # Passthrough for datavault4dbt global variables. Rendered verbatim into the
    # `vars:` block of dbt_project.yml. The engine does not curate or validate
    # the key list — that is owned by the caller (e.g. Studio). The CLI reads
    # them from config.yml's `dbt_project.vars` (an imported dbt project's).
    #
    # `hash=False` keeps this frozen dataclass hashable: a dict field would
    # otherwise make every `hash(config)` raise TypeError. It stays part of
    # `__eq__`, so equal configs still hash equal.
    global_vars: dict[str, Any] = field(default_factory=dict, hash=False)

    # An imported dbt project's dbt_project.yml (spec D20, D25), rendered into
    # the generated one: the project's models: block (folder-level settings,
    # without the project-name level) and its other top-level settings
    # (seeds:, snapshots:, on-run-start, dispatch, paths, other packages'
    # models: entries, ...). Empty: TurboVault's own dbt_project.yml.
    dbt_project_models: dict[str, Any] = field(default_factory=dict, hash=False)
    dbt_project_settings: dict[str, Any] = field(default_factory=dict, hash=False)
    # The dbt project's packages (packages.yml's list, spec D28), written into
    # the generated packages.yml with datavault4dbt. Empty: TurboVault's own.
    dbt_packages: list[dict[str, Any]] = field(default_factory=list, hash=False)
    # The packages dbt searches for datavault4dbt's macros before
    # datavault4dbt (dbt_project.yml's dispatch:); empty: none written
    datavault4dbt_dispatch: list[str] = field(default_factory=list, hash=False)

    # dbt profile referenced by `profile:` in dbt_project.yml.
    profile_name: str = "default"

    # Per-layer settings of the `models:` block in dbt_project.yml. The
    # defaults reproduce the project the engine has always generated.
    control_schema: str | None = "control"
    control_materialization: str = "table"
    staging_materialization: str = "view"
    raw_vault_materialization: str = "incremental"
    business_vault_materialization: str = "table"
    # Models inherit their layer's materialization from dbt_project.yml. While
    # set, models that differ from their layer by nature (satellite _v1 and
    # reference table views, PITs, snapshot controls) keep their own in their
    # config() block. Off: every model follows its layer.
    model_specific_materializations: bool = True
    # Per-model overrides of those own materializations, keyed by model kind
    # (satellite_v1, reference_table, pit, snapshot_control_v0,
    # snapshot_control_v1). Kinds left out keep their default.
    model_materializations: dict[str, str] = field(default_factory=dict, hash=False)
    # Whether the models of a kind (stage, hub, link, satellite_v0, ...) get
    # their .yml file; a kind left out does. A model's own setting
    # (ModelOutput.generate_yaml) wins.
    model_yaml: dict[str, bool] = field(default_factory=dict, hash=False)
    # Which columns of a source table its dbt source lists: all, or described
    # (those with a description or a test)
    source_columns: str = "all"
    # Where generated tests' arguments go: top_level or nested (arguments:)
    test_arguments: str = "top_level"
    # Which generated tests are on ("hash_key_not_null": False, ...; spec
    # D56): tests left out are, generate_tests turns all off
    tests: dict[str, bool] = field(default_factory=dict, hash=False)
    # Whether YAML describes models and columns without a stored description
    # with a generic text (spec D55)
    default_descriptions: bool = True
    # Whether a dbt project's model file building what TurboVault generates
    # (in another format) is kept rather than replaced (spec D53)
    keep_unchanged_files: bool = False

    # Opt-in profiles.yml. `profiles` maps a profile name to
    # `{"target": ..., "outputs": {<target>: {"type": <adapter>, ...}}}` and is
    # rendered verbatim; the engine does not curate adapter fields (Studio
    # does). Secrets must be `{{ env_var('...') }}` references — literal values
    # for known secret keys are rejected (see generation.profiles_yml).
    # Set only by embedded callers: config.yml has no equivalent, so
    # `from_turbovault_config` leaves both at their defaults.
    generate_profiles_yml: bool = False
    profiles: dict[str, Any] = field(default_factory=dict, hash=False)

    # SQLMesh project settings (for --type sqlmesh output).
    # None = no dialect: the user fills it into config.yaml / config.json later.
    sqlmesh_dialect: str | None = "duckdb"
    sqlmesh_gateway: str = "local"
    sqlmesh_start: str = "2020-01-01"
    # Driver line for requirements.txt (e.g. "sqlmesh[mssql]"). None derives it
    # from the dialect; an empty string writes no driver line.
    sqlmesh_requirement: str | None = None

    # datavault4sqlmesh DV config keys rendered into config.json.
    # Stored as a tuple-of-pairs for frozen-dataclass hashability; convert
    # with `sqlmesh_dv_config_dict` property before use.
    sqlmesh_dv_config: tuple[tuple[str, Any], ...] = field(default=(), hash=False)

    @property
    def sqlmesh_dv_config_dict(self) -> dict[str, Any]:
        """Return SQLMesh DV config as a plain dict for rendering."""
        return dict(self.sqlmesh_dv_config)

    @classmethod
    def from_turbovault_config(cls, config: TurboVaultConfig) -> EngineRuntimeConfig:
        """Create runtime config from the CLI/project YAML Pydantic config."""
        sm = config.output.sqlmesh
        dv_config_pairs: tuple[tuple[str, Any], ...] = tuple(
            (k, v)
            for k, v in {
                "ldts_alias": sm.ldts_alias,
                "rsrc_alias": sm.rsrc_alias,
                "ledts_alias": sm.ledts_alias,
                "hash": sm.hash,
                "end_of_all_times": sm.end_of_all_times,
                "beginning_of_all_times": sm.beginning_of_all_times,
                "hashkey_input_case_sensitive": sm.hashkey_input_case_sensitive,
                "hashdiff_input_case_sensitive": sm.hashdiff_input_case_sensitive,
                "use_trim": sm.use_trim,
                "quote_identifiers": sm.quote_identifiers,
                "ghost_record_rsrc": sm.ghost_record_rsrc,
                "ghost_record_error_rsrc": sm.ghost_record_error_rsrc,
            }.items()
            if v is not None
        )
        return cls(
            project_name=config.project.name,
            project_description=config.project.description,
            stage_schema=config.configuration.stage_schema,
            stage_database=config.configuration.stage_database,
            rdv_schema=config.configuration.rdv_schema,
            rdv_database=config.configuration.rdv_database,
            bdv_schema=config.configuration.bdv_schema,
            bdv_database=config.configuration.bdv_database,
            hashdiff_naming=config.configuration.hashdiff_naming or cls.hashdiff_naming,
            hashkey_naming=config.configuration.hashkey_naming or cls.hashkey_naming,
            satellite_v0_naming=config.configuration.satellite_v0_naming
            or cls.satellite_v0_naming,
            satellite_v1_naming=config.configuration.satellite_v1_naming
            or cls.satellite_v1_naming,
            record_tracking_satellite_naming=(
                config.configuration.record_tracking_satellite_naming
                or cls.record_tracking_satellite_naming
            ),
            effectivity_satellite_naming=(
                config.configuration.effectivity_satellite_naming
                or cls.effectivity_satellite_naming
            ),
            stage_naming=config.configuration.stage_naming or cls.stage_naming,
            prestage_naming=(
                config.configuration.prestage_naming or cls.prestage_naming
            ),
            default_record_source_value=(
                config.configuration.default_record_source_value
            ),
            default_static_part_of_record_source=(
                config.configuration.default_static_part_of_record_source
            ),
            default_load_date_value=config.configuration.default_load_date_value,
            include_source_columns=config.configuration.include_source_columns,
            enable_ghost_records=config.configuration.enable_ghost_records,
            add_default_tags=config.configuration.add_default_tags,
            folders=dict(config.configuration.folders or {}),
            use_model_folders=config.configuration.use_model_folders,
            use_delivery_method=config.configuration.use_delivery_method,
            delivery_method=config.configuration.delivery_method,
            profile_name=config.configuration.profile_name,
            control_schema=config.configuration.control_schema,
            control_materialization=config.configuration.control_materialization,
            staging_materialization=config.configuration.staging_materialization,
            raw_vault_materialization=config.configuration.raw_vault_materialization,
            business_vault_materialization=(
                config.configuration.business_vault_materialization
            ),
            model_specific_materializations=(
                config.configuration.model_specific_materializations
            ),
            model_materializations=dict(config.configuration.model_materializations),
            dbt_project_name=config.output.dbt_project_name or config.project.name,
            global_vars=dict(config.dbt_project.vars) if config.dbt_project else {},
            dbt_project_models=(
                dict(config.dbt_project.models) if config.dbt_project else {}
            ),
            dbt_project_settings=(
                dict(config.dbt_project.settings) if config.dbt_project else {}
            ),
            dbt_packages=(
                [dict(package) for package in config.dbt_project.packages]
                if config.dbt_project
                else []
            ),
            datavault4dbt_dispatch=(
                list(config.dbt_project.datavault4dbt_dispatch)
                if config.dbt_project
                else []
            ),
            create_zip=config.output.create_zip,
            export_sources=config.output.export_sources,
            generate_tests=config.output.generate_tests,
            model_yaml=dict(config.output.model_yaml),
            source_columns=config.output.source_columns,
            test_arguments=config.output.test_arguments,
            tests={str(key): on for key, on in config.output.tests.items()},
            default_descriptions=config.output.default_descriptions,
            keep_unchanged_files=config.output.keep_unchanged_files,
            generate_dbml=config.output.generate_dbml,
            sqlmesh_dialect=sm.dialect,
            sqlmesh_gateway=sm.gateway,
            sqlmesh_start=sm.start,
            sqlmesh_requirement=sm.requirement,
            sqlmesh_dv_config=dv_config_pairs,
        )

    @classmethod
    def from_project(cls, project: Project) -> EngineRuntimeConfig:
        """
        Create runtime config for a project.

        If the standalone CLI project has a ``config.yml`` it is used.  Embedded
        callers such as Studio usually keep ``project_directory`` empty; in that
        case — or when the project has no ``config.yml`` — sensible Engine
        defaults are returned.

        Raises:
            ConfigValidationError: the project's ``config.yml`` exists but is
                invalid. Falling back to defaults instead would silently drop
                every setting in it (schemas, naming, materializations).
        """
        if getattr(project, "project_directory", None):
            try:
                config = project.load_config()
            except FileNotFoundError:
                pass
            else:
                return cls.from_turbovault_config(config)

        return cls(
            project_name=project.name,
            project_description=project.description,
            dbt_project_name=project.name,
        )

    def with_settings(self, values: Mapping[str, Any]) -> EngineRuntimeConfig:
        """A copy with ``values`` applied, keyed like an import's suggested
        settings (spec D28): by field, a dotted key setting one entry of a
        mapping field (``folders.raw_vault``, ``model_materializations.pit``).
        """
        changes: dict[str, Any] = {}
        for key, value in values.items():
            name, _, entry = key.partition(".")
            if not hasattr(self, name):
                raise ValueError(f"Unknown project setting: {key}")
            if entry:
                mapping = changes.setdefault(name, dict(getattr(self, name) or {}))
                mapping[entry] = value
            else:
                changes[name] = value
        return replace(self, **changes)

    def get_schema(self, schema_type: str) -> str:
        """Return the configured schema for ``stage``, ``rdv``, or ``bdv``."""
        value = getattr(self, f"{schema_type}_schema", None)
        if value:
            return value
        return schema_type

    def get_naming_pattern(self, pattern_key: str) -> str:
        """Return a configured naming pattern by key."""
        defaults = {
            "satellite_v0_naming": self.satellite_v0_naming,
            "satellite_v1_naming": self.satellite_v1_naming,
            "record_tracking_satellite_naming": self.record_tracking_satellite_naming,
            "effectivity_satellite_naming": self.effectivity_satellite_naming,
            "stage_naming": self.stage_naming,
            "prestage_naming": self.prestage_naming,
            "hashkey_naming": self.hashkey_naming,
            "hashdiff_naming": self.hashdiff_naming,
        }
        return defaults.get(pattern_key, f"{{{pattern_key}}}")


def resolve_runtime_config(
    project: Project, runtime_config: EngineRuntimeConfig | None = None
) -> EngineRuntimeConfig:
    """Return the explicit runtime config, or derive one from the project."""
    return runtime_config or EngineRuntimeConfig.from_project(project)
