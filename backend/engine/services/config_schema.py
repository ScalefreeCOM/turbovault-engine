"""
Configuration schema for TurboVault Engine.

Defines Pydantic models for validating config.yml structure with strong typing.
"""

from __future__ import annotations

import os
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Materializations dbt accepts for the layers the generated project configures.
DbtMaterialization = Literal["table", "view", "incremental", "ephemeral"]

# Each test the generated models' YAML writes, as "<column>_<test>": the keys
# of output.tests (spec D56).
GeneratedTest = Literal[
    # A Hub's or Link's own hash key; not_null also a PIT's tracked hash key
    "hash_key_unique",
    "hash_key_not_null",
    # A Hub's business keys (not_null); a reference Hub's keys (unique only
    # where it has one)
    "business_key_unique",
    "business_key_not_null",
    # A Link's foreign hash keys; relationships: on its Hub's hash key
    "foreign_key_not_null",
    "foreign_key_relationships",
    # A satellite's parent hash key, a reference satellite's reference keys;
    # relationships: on the parent
    "parent_key_not_null",
    "parent_key_relationships",
    # A PIT's dimension key
    "dimension_key_unique",
    "dimension_key_not_null",
    # A snapshot control's snapshot date
    "snapshot_date_unique",
    "snapshot_date_not_null",
]

# Models whose own materialization (in their config() block) can be set.
# The kinds of models that have a .yml file (a pre-stage belongs to the dbt
# project): the keys of model_yaml.
YamlModelKind = Literal[
    "stage",
    "hub",
    "link",
    "satellite_v0",
    "satellite_v1",
    "effectivity_satellite",
    "record_tracking_satellite",
    "pit",
    "reference_table",
    "snapshot_control_v0",
    "snapshot_control_v1",
]

ModelKind = Literal[
    "satellite_v1",
    "reference_table",
    "pit",
    "snapshot_control_v0",
    "snapshot_control_v1",
]

# Default own materialization of each of those models. Derived views
# (satellite _v1, reference tables) recompute load-end dates and current rows
# on every query; as incremental models they would append duplicates. PITs and
# the snapshot control table are loaded incrementally by their datavault4dbt
# macros.
MODEL_MATERIALIZATION_DEFAULTS: dict[str, str] = {
    "satellite_v1": "view",
    "reference_table": "view",
    "pit": "incremental",
    "snapshot_control_v0": "incremental",
    "snapshot_control_v1": "view",
}


def _sanitize_path_string(v: object) -> str:
    """
    Normalise a raw path value before Pydantic coerces it to ``Path``.

    Handles the common issues that arise when users paste or drag-and-drop
    paths on Windows/macOS:
    - Strips surrounding whitespace
    - Strips one layer of enclosing double- or single-quotes
      (e.g. ``"C:\\path\\file.xlsx"`` → ``C:\\path\\file.xlsx``)
    - Expands ``~`` (user home) and ``%ENV_VAR%`` / ``$ENV_VAR`` references
    """
    raw = str(v).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        raw = raw[1:-1].strip()
    raw = os.path.expanduser(os.path.expandvars(raw))
    return raw


class SourceType(str, Enum):
    """Supported source metadata types."""

    EXCEL = "excel"
    SQLITE = "sqlite"
    JSON = "json"
    IRIS = "iris"


class DatabaseEngine(str, Enum):
    """Supported database backends."""

    SQLITE = "sqlite3"
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    ORACLE = "oracle"
    MSSQL = "mssql"
    SNOWFLAKE = "snowflake"


class DatabaseConfig(BaseModel):
    """
    Database connection configuration.

    Allows configuring external databases (PostgreSQL, MySQL, etc.)
    instead of the default SQLite.
    """

    engine: DatabaseEngine = Field(
        DatabaseEngine.SQLITE,
        description="Database backend engine",
    )
    name: str = Field(
        ...,
        description="Database name (or file path for SQLite)",
    )
    user: str | None = Field(
        None,
        description="Database username (not required for SQLite)",
    )
    password: str | None = Field(
        None,
        description="Database password (not required for SQLite)",
    )
    host: str | None = Field(
        None,
        description="Database host (not required for SQLite)",
    )
    port: int | None = Field(
        None,
        description="Database port (not required for SQLite)",
    )
    options: dict[str, str] | None = Field(
        None,
        description="Additional database options (e.g., sslmode, charset)",
    )

    @model_validator(mode="after")
    def validate_required_fields(self) -> DatabaseConfig:
        """Validate that required fields are present based on engine type."""
        # SQLite only needs name (file path)
        if self.engine == DatabaseEngine.SQLITE:
            return self

        # All other databases require user, password, and host
        missing_fields = []

        if not self.user:
            missing_fields.append("user")
        if not self.password:
            missing_fields.append("password")
        if not self.host:
            missing_fields.append("host")

        if missing_fields:
            raise ValueError(
                f"Database engine '{self.engine}' requires the following fields: "
                f"{', '.join(missing_fields)}"
            )

        return self

    def to_django_config(
        self, base_dir: Path | None = None
    ) -> dict[str, str | int | dict]:
        """
        Convert to Django DATABASES configuration format.

        Args:
            base_dir: Base directory for resolving relative SQLite paths

        Returns:
            Dictionary compatible with Django DATABASES setting
        """

        if self.engine.value == "mssql":
            django_engine = "mssql"
        elif self.engine.value == "snowflake":
            django_engine = "django_snowflake"
        else:
            django_engine = f"django.db.backends.{self.engine.value}"

        config: dict[str, str | int | dict] = {
            "ENGINE": django_engine,
            "NAME": self.name,
        }

        # For SQLite, resolve path relative to base_dir if provided
        if self.engine == DatabaseEngine.SQLITE and base_dir:
            db_path = Path(self.name)
            if not db_path.is_absolute():
                config["NAME"] = str(base_dir / db_path)

        # Add connection parameters for non-SQLite databases
        if self.engine != DatabaseEngine.SQLITE:
            if self.user:
                config["USER"] = self.user
            if self.password:
                config["PASSWORD"] = self.password
            if self.host:
                config["HOST"] = self.host
            if self.port:
                config["PORT"] = self.port

        # Add Snowflake mapping
        if self.engine.value == "snowflake" and self.options:
            if "account" in self.options:
                config["ACCOUNT"] = self.options["account"]
            if "warehouse" in self.options:
                config["WAREHOUSE"] = self.options["warehouse"]
            if "schema" in self.options:
                config["SCHEMA"] = self.options["schema"]

        # Add additional options if provided
        if self.options:
            config["OPTIONS"] = self.options

        return config


class ProjectInfo(BaseModel):
    """Project metadata and identification."""

    name: str = Field(
        ...,
        min_length=1,
        description="Project name (will be used as dbt project name if not specified)",
    )
    description: str | None = Field(None, description="Optional project description")

    @field_validator("name")
    @classmethod
    def validate_project_name(cls, v: str) -> str:
        """Validate project name is not just whitespace."""
        if not v.strip():
            raise ValueError("Project name cannot be empty or whitespace")
        return v.strip()


class ExcelSourceConfig(BaseModel):
    """Configuration for importing metadata from Excel."""

    type: Literal[SourceType.EXCEL] = Field(
        SourceType.EXCEL, description="Source type (must be 'excel')"
    )
    path: Path = Field(..., description="Path to Excel file containing source metadata")

    @field_validator("path", mode="before")
    @classmethod
    def sanitize_path(cls, v: object) -> str:
        """Strip quotes, whitespace, and expand user/env-var references."""
        return _sanitize_path_string(v)

    @field_validator("path")
    @classmethod
    def validate_path_exists(cls, v: Path) -> Path:
        """Warn if file doesn't exist (not error, file might be created later)."""
        if not v.exists():
            import warnings

            warnings.warn(
                f"Excel file not found: {v}. It will need to exist before import.",
                stacklevel=2,
            )
        return v


class SqliteSourceConfig(BaseModel):
    """Configuration for importing metadata from SQLite."""

    type: Literal[SourceType.SQLITE] = Field(
        SourceType.SQLITE, description="Source type (must be 'sqlite')"
    )
    path: Path = Field(
        ..., description="Path to SQLite database containing source metadata"
    )

    @field_validator("path", mode="before")
    @classmethod
    def sanitize_path(cls, v: object) -> str:
        """Strip quotes, whitespace, and expand user/env-var references."""
        return _sanitize_path_string(v)

    @field_validator("path")
    @classmethod
    def validate_path_exists(cls, v: Path) -> Path:
        """Warn if file doesn't exist."""
        if not v.exists():
            import warnings

            warnings.warn(
                f"SQLite database not found: {v}. It will need to exist before import.",
                stacklevel=2,
            )
        return v


class JsonSourceConfig(BaseModel):
    """Configuration for importing metadata from a TurboVault JSON export."""

    type: Literal[SourceType.JSON] = Field(
        SourceType.JSON, description="Source type (must be 'json')"
    )
    path: Path = Field(
        ..., description="Path to JSON export file containing project metadata"
    )

    @field_validator("path")
    @classmethod
    def validate_path_exists(cls, v: Path) -> Path:
        """Warn if file doesn't exist."""
        if not v.exists():
            import warnings

            warnings.warn(
                f"JSON file not found: {v}. It will need to exist before import.",
                stacklevel=2,
            )
        return v


class IrisSourceConfig(BaseModel):
    """Configuration for importing metadata from an IRiS three-file export."""

    type: Literal[SourceType.IRIS] = Field(
        SourceType.IRIS, description="Source type (must be 'iris')"
    )
    path: Path = Field(
        ...,
        description="Path to the directory holding the IRiS Source_* / "
        "DataVault_* / Mappings_* workbooks",
    )

    @field_validator("path", mode="before")
    @classmethod
    def sanitize_path(cls, v: object) -> str:
        """Strip quotes, whitespace, and expand user/env-var references."""
        return _sanitize_path_string(v)

    @field_validator("path")
    @classmethod
    def validate_path_exists(cls, v: Path) -> Path:
        """Warn if the directory doesn't exist."""
        if not v.exists():
            import warnings

            warnings.warn(
                f"IRiS directory not found: {v}. It will need to exist before "
                "import.",
                stacklevel=2,
            )
        return v


class ProjectConfiguration(BaseModel):
    """Project-level Data Vault configuration."""

    stage_schema: str | None = Field(
        "stage",
        description="Schema name for staging layer (null: no custom schema, models build into the target's schema)",
    )
    stage_database: str | None = Field(
        None, description="Optional database name for staging layer"
    )
    rdv_schema: str | None = Field(
        "rdv",
        description="Schema name for Raw Data Vault layer (null: no custom schema, models build into the target's schema)",
    )
    rdv_database: str | None = Field(
        None, description="Optional database name for Raw Data Vault layer"
    )
    bdv_schema: str | None = Field(
        "bdv",
        description="Schema name for Business Data Vault layer (null: no custom schema, models build into the target's schema)",
    )
    bdv_database: str | None = Field(
        None, description="Optional database name for Business Data Vault layer"
    )
    hashdiff_naming: str | None = Field(
        None, description="Naming pattern for hashdiff columns"
    )
    hashkey_naming: str | None = Field(
        None, description="Naming pattern for hub/link hashkey columns"
    )
    satellite_v0_naming: str | None = Field(
        None, description="Naming pattern for v0 satellite models"
    )
    satellite_v1_naming: str | None = Field(
        None, description="Naming pattern for v1 satellite models"
    )
    record_tracking_satellite_naming: str | None = Field(
        None, description="Naming pattern for record-tracking satellite models"
    )
    effectivity_satellite_naming: str | None = Field(
        None, description="Naming pattern for effectivity satellite models"
    )
    stage_naming: str | None = Field(
        None,
        description=(
            "Naming pattern for stage models; placeholders [[ source_system ]] "
            "and [[ source_table ]] (default: stg__[[ source_system ]]__[[ source_table ]])"
        ),
    )
    prestage_naming: str | None = Field(
        None,
        description=(
            "Naming pattern for the pre-stage models stages read (default: "
            "pstg__[[ source_system ]]__[[ source_table ]])"
        ),
    )
    default_record_source_value: str | None = Field(
        None,
        description=(
            "Record source of tables and source systems that set none: a column, "
            "SQL, or fixed text after a '!'"
        ),
    )
    default_static_part_of_record_source: str | None = Field(
        None,
        description="Static part of the record source of tables that set none",
    )
    default_load_date_value: str | None = Field(
        None,
        description="Load date of tables and source systems that set none",
    )
    include_source_columns: bool = Field(
        True,
        description=(
            "Whether stages pass all source columns on, for source tables and "
            "systems that set nothing (datavault4dbt include_source_columns)"
        ),
    )
    enable_ghost_records: bool = Field(
        True,
        description=(
            "Whether stages add ghost records, for source tables and systems that "
            "set nothing"
        ),
    )
    folders: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Where generated models go: folder patterns per layer (control, "
            "sources, prestaging, staging, raw_vault, business_vault) and kind "
            "of model (stage, hub, link, satellite, satellite_v1, "
            "effectivity_satellite, record_tracking_satellite, reference_table, "
            "pit, snapshot_control), with [[ group ]], [[ group_name ]], "
            "[[ source_system ]] and [[ source_system_name ]] (the _name ones as "
            "spelled, with / and \\ as _). Unset ones keep TurboVault's layout"
        ),
    )
    use_model_folders: bool = Field(
        True,
        description=(
            "Generate models in the folders stored for them (an imported dbt "
            "project's); off: in the folder patterns, keeping the settings their "
            "original folders gave them"
        ),
    )
    add_default_tags: bool = Field(
        True,
        description=(
            "Give generated models TurboVault's default tags (hub, raw_vault, "
            "the group, ...); a model's own tags are added either way. A dbt "
            "project import suggests turning it off"
        ),
    )
    use_delivery_method: bool = Field(
        False,
        description=(
            "Use the delivery method of source tables: models loading only "
            "single-batch sources use datavault4dbt's single-batch logic "
            "(source_is_single_batch)"
        ),
    )
    delivery_method: Literal["single_batch", "multi_batch"] = Field(
        "multi_batch",
        description="Delivery method of source tables and systems that set none",
    )

    # dbt project settings (dbt_project.yml). Defaults match the project the
    # engine has always generated.
    profile_name: str = Field(
        "default", description="dbt profile referenced by dbt_project.yml"
    )
    control_schema: str | None = Field(
        "control",
        description="Schema name for the control layer (null: no custom schema, models build into the target's schema)",
    )
    control_materialization: DbtMaterialization = Field(
        "table", description="Materialization of the control layer"
    )
    staging_materialization: DbtMaterialization = Field(
        "view", description="Materialization of the staging layer"
    )
    raw_vault_materialization: DbtMaterialization = Field(
        "incremental", description="Materialization of the Raw Data Vault layer"
    )
    business_vault_materialization: DbtMaterialization = Field(
        "table", description="Materialization of the Business Data Vault layer"
    )
    model_specific_materializations: bool = Field(
        True,
        description=(
            "Keep the own materialization of models that differ from their "
            "layer (satellite _v1 and reference tables as view, PIT and "
            "snapshot control v0 incremental, snapshot control v1 view) in "
            "their config() block; off: every model follows its layer"
        ),
    )
    model_materializations: dict[ModelKind, DbtMaterialization] = Field(
        default_factory=dict,
        description=(
            "Overrides of those own materializations per model kind; kinds "
            "left out keep their default"
        ),
    )

    @field_validator("folders")
    @classmethod
    def validate_folders(cls, v: dict[str, str]) -> dict[str, str]:
        """Known keys and patterns that stay inside the dbt project."""
        from engine.services.generation.folder_config import (
            FOLDER_KEYS,
            folder_pattern_error,
        )

        unknown = sorted(set(v) - FOLDER_KEYS)
        if unknown:
            raise ValueError(
                "Unknown folders: "
                + ", ".join(unknown)
                + " (use "
                + ", ".join(sorted(FOLDER_KEYS))
                + ")"
            )
        for pattern in v.values():
            if error := folder_pattern_error(str(pattern)):
                raise ValueError(error)
        return {key: str(pattern) for key, pattern in v.items() if pattern}

    @field_validator("stage_schema", "rdv_schema", "bdv_schema", "control_schema")
    @classmethod
    def validate_schema_name(cls, v: str | None) -> str | None:
        """Validate schema name is a valid SQL identifier (null: none)."""
        if v is None:
            return None
        if not v:
            raise ValueError("Schema name cannot be empty")

        # Basic SQL identifier validation
        if not v.replace("_", "").replace("-", "").isalnum():
            raise ValueError(
                f"Schema name '{v}' contains invalid characters. "
                "Use only letters, numbers, underscores, and hyphens."
            )

        return v


class SQLMeshConfig(BaseModel):
    """SQLMesh project and datavault4sqlmesh configuration."""

    # SQLMesh project settings (rendered into config.yaml)
    dialect: str | None = Field(
        "duckdb",
        description=(
            "SQL dialect for SQLMesh and datavault4sqlmesh; null to leave it out "
            "and fill in config.yaml / config.json manually"
        ),
    )
    gateway: str = Field("local", description="Default SQLMesh gateway name")
    start: str = Field(
        "2020-01-01", description="Model default start date (YYYY-MM-DD)"
    )
    requirement: str | None = Field(
        None,
        description=(
            "Database driver line for requirements.txt (e.g. 'sqlmesh[mssql]'); "
            "derived from the dialect when unset, '' for none"
        ),
    )

    # datavault4sqlmesh DV config keys (rendered into config.json)
    ldts_alias: str | None = Field(None, description="Load date timestamp column alias")
    rsrc_alias: str | None = Field(None, description="Record source column alias")
    ledts_alias: str | None = Field(
        None, description="Load end date timestamp column alias"
    )
    hash: str | None = Field(None, description="Hash algorithm override")
    end_of_all_times: str | None = Field(
        None, description="End-of-all-times sentinel value"
    )
    beginning_of_all_times: str | None = Field(
        None, description="Beginning-of-all-times sentinel value"
    )
    hashkey_input_case_sensitive: bool | None = Field(
        None, description="Hash key input case sensitivity"
    )
    hashdiff_input_case_sensitive: bool | None = Field(
        None, description="Hash diff input case sensitivity"
    )
    use_trim: bool | None = Field(
        None, description="Whether to trim inputs before hashing"
    )
    quote_identifiers: bool | None = Field(
        None, description="Whether to quote SQL identifiers"
    )
    ghost_record_rsrc: str | None = Field(None, description="Ghost record source value")
    ghost_record_error_rsrc: str | None = Field(
        None, description="Ghost record error source value"
    )


class OutputConfiguration(BaseModel):
    """dbt project output configuration."""

    # Output path overrides — all are optional.
    # When absent the generate command falls back to the convention:
    #   exports/dbt_project/  exports/json/  exports/dbml/
    dbt_project_dir: Path | None = Field(
        None,
        description="Custom directory for generated dbt project (default: exports/dbt_project/)",
    )
    json_output_dir: Path | None = Field(
        None,
        description="Custom directory for JSON exports (default: exports/json/)",
    )
    dbml_output_dir: Path | None = Field(
        None,
        description="Custom directory for DBML exports (default: exports/dbml/)",
    )
    iris_output_dir: Path | None = Field(
        None,
        description="Custom directory for IRiS exports (default: exports/iris/)",
    )
    sqlmesh_output_dir: Path | None = Field(
        None,
        description="Custom directory for SQLMesh project (default: exports/sqlmesh/)",
    )

    dbt_project_name: str | None = Field(
        None, description="Name of the dbt project (defaults to project.name)"
    )
    create_zip: bool = Field(
        False, description="Whether to create a ZIP archive of the generated project"
    )

    # Export control options
    export_sources: bool = Field(
        True, description="Whether to include source system definitions in export"
    )

    generate_tests: bool = Field(
        True,
        description=(
            "Whether the generated models' YAML has dbt tests (data_tests); "
            "a satellite's v1 view never has its own"
        ),
    )

    tests: dict[GeneratedTest, bool] = Field(
        default_factory=dict,
        description=(
            "Which of the tests the generated models' YAML writes are on, e.g. "
            "{hash_key_not_null: false}; tests left out are. Keys: "
            "<column>_<test> for hash_key, business_key, foreign_key, "
            "parent_key, dimension_key and snapshot_date columns and the "
            "unique, not_null and relationships tests (see the "
            "documentation). generate_tests off turns all off"
        ),
    )

    default_descriptions: bool = Field(
        True,
        description=(
            "Whether the generated models' YAML describes a model or column "
            "without a stored description with a generic text ('Load date "
            "timestamp', 'Hash key for ...'). Off: only stored descriptions "
            "are written"
        ),
    )

    model_yaml: dict[YamlModelKind, bool] = Field(
        default_factory=dict,
        description=(
            "Whether the models of a kind get their .yml file (description, "
            "columns, tests), e.g. {satellite_v1: false}; kinds left out do. A "
            "model's own setting wins"
        ),
    )

    source_columns: Literal["all", "described"] = Field(
        "all",
        description=(
            "Which columns of a source table its dbt source lists: all, or "
            "described, only those with a description or a test (a dbt "
            "project's sources often list none)"
        ),
    )

    test_arguments: Literal["top_level", "nested"] = Field(
        "top_level",
        description=(
            "Where the generated tests' arguments go (a relationships test's to "
            "and field): top_level, which every dbt version reads (dbt 1.10+ "
            "warns that it is deprecated), or nested under arguments:, which "
            "dbt 1.12+ expects (older versions only with the flag "
            "require_generic_test_arguments_property)"
        ),
    )

    keep_unchanged_files: bool = Field(
        False,
        description=(
            "Whether generating into a dbt project keeps a model file that "
            "builds what TurboVault generates in another format: the same "
            "datavault4dbt call (yaml_metadata resolved, the macro's defaults "
            "applied) and config(), and no SQL of its own. Off: TurboVault's "
            "file replaces it"
        ),
    )

    generate_dbml: bool = Field(
        False,
        description="Whether to generate DBML file alongside dbt project (for future use)",
    )

    sqlmesh: SQLMeshConfig = Field(
        default_factory=SQLMeshConfig,
        description="SQLMesh project and datavault4sqlmesh configuration",
    )


class DbtProjectConfig(BaseModel):
    """The dbt project this TurboVault project belongs to (spec D11, D18, D25).

    The CLI imports from it (its ``target/manifest.json``, catalog,
    ``dbt_project.yml`` and package files) when no source is given. An
    import from a dbt project keeps its ``dbt_project.yml`` settings here,
    and generation writes them into the generated ``dbt_project.yml``.
    """

    path: Path | None = Field(
        None,
        description=(
            "Folder of the dbt project, absolute or relative to the directory "
            "the CLI runs in"
        ),
    )
    vars: dict[str, Any] = Field(
        default_factory=dict,
        description="Variables of the dbt project (datavault4dbt's and others)",
    )
    models: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "The project's models: block of dbt_project.yml (folder-level "
            "settings), without the project-name level"
        ),
    )
    settings: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Other dbt_project.yml settings, written as they are (seeds:, "
            "snapshots:, on-run-start, dispatch, paths, other packages' models:)"
        ),
    )
    packages: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "The dbt project's packages (packages.yml's list), written into the "
            "generated packages.yml; datavault4dbt is added when missing"
        ),
    )
    datavault4dbt_dispatch: list[str] = Field(
        default_factory=list,
        description=(
            "The packages dbt searches for datavault4dbt's macros before "
            "datavault4dbt itself (dbt_project.yml's dispatch:), e.g. the "
            "project and a package with its own versions of them. Empty: no "
            "dispatch is written, and dbt searches the project first"
        ),
    )

    @field_validator("path", mode="before")
    @classmethod
    def sanitize_path(cls, v: object) -> str | None:
        """Strip quotes and whitespace from the path."""
        if v is None:
            return None
        return _sanitize_path_string(v)


class TurboVaultConfig(BaseModel):
    """
    Root configuration model for TurboVault Engine.

    This is the main config object loaded from config.yml.
    """

    project: ProjectInfo = Field(..., description="Project information")
    source: (
        ExcelSourceConfig
        | SqliteSourceConfig
        | JsonSourceConfig
        | IrisSourceConfig
        | None
    ) = Field(None, description="Optional source metadata import configuration")
    database: DatabaseConfig | None = Field(
        None,
        description="Optional database configuration (defaults to SQLite if not specified)",
    )
    configuration: ProjectConfiguration = Field(
        default_factory=ProjectConfiguration,
        description="Project-level Data Vault configuration",
    )
    output: OutputConfiguration = Field(
        default_factory=OutputConfiguration,
        description="dbt project output configuration",
    )
    dbt_project: DbtProjectConfig | None = Field(
        None,
        description="The dbt project to import from (dbt project import)",
    )

    @model_validator(mode="after")
    def set_default_dbt_project_name(self) -> TurboVaultConfig:
        """Set dbt_project_name to project.name if not specified."""
        if self.output.dbt_project_name is None:
            self.output.dbt_project_name = self.project.name
        return self

    model_config = {
        "extra": "forbid",  # Don't allow unknown fields
        "str_strip_whitespace": True,
    }
