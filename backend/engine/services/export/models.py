"""
Intermediate Pydantic models for Data Vault export.

These models provide a target-agnostic representation of the Data Vault
that can be serialized to various output formats (JSON, dbt, DBML, etc.).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from engine.models.output_attributes import (
    OUTPUT_KINDS_BY_ENTITY,
    output_attribute_errors,
)

# Satellite types with a v1 view (load end date) on top of their v0 table.
V1_SATELLITE_TYPES = frozenset({"standard", "effectivity", "multi_active", "reference"})


# =============================================================================
# Generated dbt models
# =============================================================================


class ModelOutputDef(BaseModel):
    """A generated dbt model: its name and the settings it's generated with.

    ``model_name`` is always set: the stored name, else the one TurboVault
    derives. The other fields are the model's stored settings (see
    ``engine.models.ModelOutput``); None keeps TurboVault's defaults. Derived
    from the project: the JSON import doesn't read it back.
    """

    model_name: str
    folder: str | None = Field(
        None, description="Folder of the model's files, relative to the dbt project"
    )
    alias: str | None = None
    schema_name: str | None = None
    database_name: str | None = None
    materialized: str | None = None
    tags: list[str] | None = Field(
        None,
        description=(
            "The model's own tags, added to TurboVault's default tags (which "
            "the project setting add_default_tags turns off)"
        ),
    )
    config: dict[str, Any] | None = Field(
        None, description="Further config() keys, written as they are"
    )
    generate_yaml: bool | None = Field(
        None,
        description=(
            "Whether the model gets its .yml file; None: the project's setting "
            "for its kind"
        ),
    )

    def settings(self) -> dict[str, Any]:
        """The stored config() settings, without empty values."""
        values = {
            "materialized": self.materialized,
            "alias": self.alias,
            "schema": self.schema_name,
            "database": self.database_name,
        }
        settings: dict[str, Any] = {k: v for k, v in values.items() if v}
        if self.tags:
            settings["tags"] = list(self.tags)
        settings.update(self.config or {})
        return settings


# =============================================================================
# Output attributes: what an entity stores for its dbt models (#442)
# =============================================================================


class ModelOutputAttributes(BaseModel):
    """File path, name and config of one generated dbt model.

    What the project stores for the model (``engine.models.ModelOutput``),
    e.g. the settings of the dbt project it was imported from. Every
    attribute is optional; generation derives what is missing. The rules for
    the values are ``engine.models.output_attributes``.
    """

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        serialize_by_alias=True,
        # `model_name` is a field here, not pydantic API.
        protected_namespaces=(),
    )

    model_name: str | None = Field(
        default=None,
        description=(
            "Model name, where it isn't the one TurboVault derives (hubs, links, "
            "PITs and reference tables are named after themselves)"
        ),
    )
    alias: str | None = Field(default=None, description="Relation name (dbt alias)")
    file_path: str | None = Field(
        default=None,
        description=(
            "Path of the model's .sql file relative to models/, with forward "
            "slashes (e.g. 'raw_vault/hubs/hub_customer.sql'). The file name is "
            "the model's name; the .yml is written next to it"
        ),
    )
    materialized: str | None = Field(default=None, description="Materialization")
    tags: list[str] | None = Field(
        default=None,
        description=(
            "The model's own tags, added to TurboVault's default tags (which "
            "the project setting add_default_tags turns off)"
        ),
    )
    schema_name: str | None = Field(
        default=None, alias="schema", description="Schema (dbt custom schema)"
    )
    database: str | None = Field(default=None, description="Database")
    custom_config_json: dict[str, Any] | None = Field(
        default=None,
        description=(
            'Further config() settings by key, e.g. {"unique_key": "hk"}. '
            "Keys with their own attribute (materialized, alias, schema, "
            "database, tags) are not allowed"
        ),
    )
    generate_yaml: bool | None = Field(
        default=None,
        description=(
            "Whether the model gets its .yml file (description, columns, tests); "
            "unset: the project's setting for its kind"
        ),
    )

    @model_validator(mode="after")
    def _check_values(self) -> ModelOutputAttributes:
        errors = output_attribute_errors(self.as_stored())
        if errors:
            raise ValueError("; ".join(errors))
        return self

    @model_serializer(mode="wrap")
    def _drop_unset(self, handler: SerializerFunctionWrapHandler) -> dict:
        # Unset attributes mean "derive it"; leaving them out keeps exports short.
        return {
            name: value for name, value in handler(self).items() if value is not None
        }

    def as_stored(self) -> dict[str, object]:
        """The attributes as the JSON format writes them."""
        return self.model_dump(exclude_none=True, by_alias=True)


class GenerationConfigDef(BaseModel):
    """An entity's ``generation_config``: output attributes by framework.

    Only ``dbt`` is defined so far, keyed by output kind (e.g. ``hub``,
    ``satellite_v1``). Kinds without stored attributes are left out.
    """

    model_config = ConfigDict(extra="forbid")

    dbt: dict[str, ModelOutputAttributes] = Field(
        default_factory=dict,
        description="Attributes of the generated dbt models, by output kind",
    )

    @model_serializer(mode="wrap")
    def _drop_empty(self, handler: SerializerFunctionWrapHandler) -> dict:
        # A framework without attributes is left out, like unset attributes.
        return {name: value for name, value in handler(self).items() if value}


def _output_kinds_of(entity: str) -> AfterValidator:
    """Reject output kinds the entity does not generate."""
    allowed = OUTPUT_KINDS_BY_ENTITY[entity]

    def check(value: GenerationConfigDef) -> GenerationConfigDef:
        unknown = [kind for kind in value.dbt if kind not in allowed]
        if unknown:
            raise ValueError(
                f"unknown dbt output kind(s) {', '.join(unknown)}; "
                f"expected one of: {', '.join(allowed)}"
            )
        return value

    return AfterValidator(check)


# `generation_config` of each entity definition.
SourceTableGenerationConfig = Annotated[
    GenerationConfigDef, _output_kinds_of("SourceTable")
]
HubGenerationConfig = Annotated[GenerationConfigDef, _output_kinds_of("Hub")]
LinkGenerationConfig = Annotated[GenerationConfigDef, _output_kinds_of("Link")]
SatelliteGenerationConfig = Annotated[
    GenerationConfigDef, _output_kinds_of("Satellite")
]
PITGenerationConfig = Annotated[GenerationConfigDef, _output_kinds_of("PIT")]
ReferenceTableGenerationConfig = Annotated[
    GenerationConfigDef, _output_kinds_of("ReferenceTable")
]
SnapshotControlGenerationConfig = Annotated[
    GenerationConfigDef, _output_kinds_of("SnapshotControlTable")
]


def _generation_config_field() -> Any:
    return Field(
        default_factory=GenerationConfigDef,
        description=(
            "What the project stores for the entity's dbt models (name, file "
            "path, config), keyed by framework and output kind, e.g. "
            '{"dbt": {"hub": {"alias": ...}}}. Empty: generation derives them'
        ),
    )


# =============================================================================
# Source Layer Models
# =============================================================================


class SourceColumnDef(BaseModel):
    """Definition of a source column."""

    column_name: str
    datatype: str
    description: str | None = None
    is_missing: bool = Field(
        default=False,
        description=(
            "The source no longer has the column: the stage adds it with NULL "
            "values (missing_columns), and the dbt source leaves it out"
        ),
    )
    data_tests: list[Any] = Field(
        default_factory=list,
        description=(
            "The column's data tests in the dbt source, as dbt's data_tests "
            "lists them (a test name, or a mapping of a test name to its "
            "arguments)"
        ),
    )


class SourceDerivedColumnDef(BaseModel):
    """A column the stage computes with a SQL expression (a derived column).

    Defined on its source table and mapped like any other column of it.
    """

    column_name: str
    expression: str = Field(
        description=(
            "SQL expression computing the value from the source table's "
            "columns, in the target platform's dialect"
        )
    )
    datatype: str | None = Field(
        default=None, description="Data type of the computed value"
    )
    description: str | None = None


class SourceTableRef(BaseModel):
    """A source table, named by its source system and its name."""

    source_system: str
    table_name: str


class SourceTableDef(BaseModel):
    """Definition of a source table with its columns and metadata."""

    table_name: str
    table_type: Literal["physical", "prestage"] = Field(
        default="physical",
        description=(
            "physical: a table of the source system, read with source(). "
            "prestage: a dbt model of the project (pre-stage) the stage reads "
            "with ref(); the dbt project maintains it"
        ),
    )
    generate_stage: bool = Field(
        default=True,
        description=(
            "Whether the table gets a stage. False: it is only declared (in "
            "sources.yml), e.g. a dbt source only a pre-stage or a prejoin reads; "
            "nothing may load from it"
        ),
    )
    reads: list[SourceTableRef] = Field(
        default_factory=list,
        description=(
            "For a pre-stage: the source tables its model reads, directly or "
            "through other models of the dbt project"
        ),
    )
    alias: str | None = None
    identifier: str | None = Field(
        default=None,
        description=(
            "The table's name in the warehouse, when it differs from "
            "table_name (the dbt source table's identifier)"
        ),
    )
    dbt_properties: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Further properties of the dbt source table, written into its "
            "sources.yml entry as they are (freshness, loaded_at_field, meta, "
            "tags, config, ...)"
        ),
    )
    data_tests: list[Any] = Field(
        default_factory=list,
        description=(
            "The table's data tests in the dbt source, as dbt's data_tests "
            "lists them"
        ),
    )
    # As the table sets them; None inherits from the system and the project.
    record_source: str | None = None
    static_part_of_record_source: str | None = None
    load_date: str | None = None
    # Stage options as the table sets them; None inherits.
    include_source_columns: bool | None = None
    enable_ghost_records: bool | None = None
    sequence_column: str | None = None
    delivery_method: Literal["single_batch", "multi_batch"] | None = None
    multi_active_key: list[str] = Field(
        default_factory=list,
        description=(
            "Multi-active table: the columns telling apart the rows active at "
            "once for one key (the stage's multi_active_config). Empty: taken "
            "from the table's multi-active satellite, if any"
        ),
    )
    multi_active_main_hashkey: str | None = Field(
        default=None,
        description=(
            "The hash key the rows are active for. Empty: the parent hash key "
            "of the table's multi-active satellite"
        ),
    )
    kept_hashed_columns: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Hash keys and hash diffs the stage computes for dbt models outside "
            "TurboVault, in datavault4dbt's hashed_columns format; written "
            "unless an entity derives a column of that name"
        ),
    )
    description: str | None = None
    columns: list[SourceColumnDef] = Field(default_factory=list)
    derived_columns: list[SourceDerivedColumnDef] = Field(
        default_factory=list,
        description="Columns the stage computes from this table's columns",
    )
    generation_config: SourceTableGenerationConfig = _generation_config_field()


class SourceSystemDef(BaseModel):
    """Definition of a source system containing multiple tables."""

    name: str
    schema_name: str
    database_name: str | None = None
    description: str | None = None
    # Inherited by the system's tables that set none.
    record_source: str | None = None
    static_part_of_record_source: str | None = None
    load_date: str | None = None
    include_source_columns: bool | None = None
    enable_ghost_records: bool | None = None
    delivery_method: Literal["single_batch", "multi_batch"] | None = None
    dbt_source_name: str | None = Field(
        default=None,
        description=(
            "The dbt source's name, when it isn't the system's technical name "
            "(the lowercased name); stages read source('<this>', ...)"
        ),
    )
    sources_file: str | None = Field(
        default=None,
        description=(
            "The YAML file the dbt source is declared in, relative to the dbt "
            "project. Systems naming the same file share it. Empty: a file "
            "of its own"
        ),
    )
    dbt_properties: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Further properties of the dbt source, written into its "
            "sources.yml entry as they are (freshness, loader, meta, ...)"
        ),
    )
    tables: list[SourceTableDef] = Field(default_factory=list)


class ColumnDescriptionDef(BaseModel):
    """A Raw Vault column's description.

    ``description`` is the column's own, ``source_description`` the one of the
    source column it is loaded from, which applies when it has none. Only
    ``description`` is read back on import, so an inherited description stays
    inherited across an export/import round trip.
    """

    description: str | None = None
    source_description: str | None = None

    @property
    def effective(self) -> str | None:
        return self.description or self.source_description


# =============================================================================
# Hub Layer Models
# =============================================================================


class HashkeyDefinition(BaseModel):
    """Definition of a hashkey with its constituent business keys."""

    hashkey_name: str
    business_keys: list[str] = Field(
        default_factory=list,
        description="Column names that compose this hashkey, in order",
    )


class HubColumnMapping(BaseModel):
    """Explicit mapping from a hub column name to its source column name."""

    hub_column: str
    source_column: str
    target_column_transformation: str | None = Field(
        default=None,
        description=(
            "Optional SQL transformation (hard business rule) applied to the "
            "source column in the stage before the business key is hashed. "
            "Belongs to the hub column, so it repeats on every source mapping "
            "of that column."
        ),
    )
    target_column_datatype: str | None = Field(
        default=None,
        description=(
            "Data type of the transformed value; the source column's data type "
            "when omitted. Repeats on every source mapping, like the "
            "transformation."
        ),
    )


class HubSourceInfo(BaseModel):
    """Information about a source table feeding a hub."""

    source_table: str
    source_system: str
    stage_name: str = Field(description="Stage model name for this source table")
    rsrc_static: str | None = Field(
        default=None,
        description="Static part of the source table's record source, if set",
    )
    business_key_columns: list[str] = Field(
        default_factory=list, description="Source columns mapped to business keys"
    )
    is_primary_source: bool = Field(
        default=True,
        description="Whether this source table is the primary source for this hub",
    )
    column_mappings: list[HubColumnMapping] = Field(
        default_factory=list,
        description="Explicit hub column → source column mappings for round-trip import",
    )
    hk_column: str | None = Field(
        default=None,
        description=(
            "The stage's hash key column this source loads, when it differs from "
            "the hub's hash key (role-playing: one stage loading the hub twice)"
        ),
    )
    source_is_single_batch: bool = Field(
        default=False,
        description="Whether the stage delivers single batches (delivery method)",
    )


class EffectivitySatelliteOptions(BaseModel):
    """Options of a hub's or link's effectivity satellite."""

    is_active_alias: str | None = Field(
        default=None, description="Name of its is_active column (None: the default)"
    )
    disable_hwm: bool = False
    additional_columns: list[str] = Field(
        default_factory=list, description="Further stage columns it carries"
    )
    source_is_single_batch: bool = Field(
        default=False,
        description="Whether its stage delivers single batches (delivery method)",
    )


class HubDefinition(BaseModel):
    """
    Definition of a Data Vault hub.

    Contains all metadata needed to generate hub-related artifacts.
    """

    hub_name: str
    hub_type: str  # "standard" or "reference"
    group: str | None = None
    hashkey: HashkeyDefinition | None = None
    business_key_columns: list[str] = Field(
        default_factory=list, description="Target hub column names for business keys"
    )
    reference_key_columns: list[str] = Field(
        default_factory=list,
        description="Target hub column names for reference keys (for reference hubs)",
    )
    additional_columns: list[str] = Field(
        default_factory=list, description="Additional non-key columns in the hub"
    )
    source_tables: list[HubSourceInfo] = Field(
        default_factory=list, description="Source tables that feed this hub"
    )
    create_record_tracking_satellite: bool = False
    create_effectivity_satellite: bool = True
    disable_hwm: bool = False
    effectivity_options: EffectivitySatelliteOptions = Field(
        default_factory=EffectivitySatelliteOptions,
        description="Options of the effectivity satellite, when the hub has one",
    )
    description: str | None = None
    column_descriptions: dict[str, ColumnDescriptionDef] = Field(
        default_factory=dict,
        description="Descriptions by hub column name, for columns that have one",
    )
    output: ModelOutputDef | None = Field(
        None, description="The hub's dbt model (None: named hub_name, defaults)"
    )
    effectivity_satellite_output: ModelOutputDef | None = Field(
        None, description="The effectivity satellite's model, when the hub has one"
    )
    record_tracking_satellite_output: ModelOutputDef | None = Field(
        None, description="The record-tracking satellite's model, when the hub has one"
    )
    generation_config: HubGenerationConfig = _generation_config_field()


# =============================================================================
# Link Layer Models
# =============================================================================


class PrejoinCondition(BaseModel):
    """Prejoin join condition for staging."""

    source_columns: list[str] = Field(
        default_factory=list, description="Join column names from source table"
    )
    target_columns: list[str] = Field(
        default_factory=list, description="Join column names from target table"
    )
    operator: str = Field(
        default="AND", description="Operator for multiple conditions: AND or OR"
    )


class PrejoinExtractionColumn(BaseModel):
    """Column extracted from target table."""

    source_column_name: str
    target_column_alias: str | None = None


class PrejoinDefinitionExport(BaseModel):
    """Prejoin definition exported to stage."""

    target_table: str = Field(description="Target table physical name to join")
    target_source_system: str | None = Field(
        default=None,
        description=(
            "Source system of the target table. Omit (or null) when the target "
            "lives in the same source system as the stage; importers fall back "
            "to the stage's own source system in that case."
        ),
    )
    target_dbt_source_name: str | None = Field(
        default=None,
        description=(
            "The name the stage's prejoin gives the target table's dbt source "
            "(src_name). Generated output only; not read on import"
        ),
    )
    target_model: str | None = Field(
        default=None,
        description=(
            "The pre-stage model of the target table, when that is a pre-stage: "
            "the stage then prejoins the model (ref_model) instead of a source"
        ),
    )
    join_conditions: PrejoinCondition = Field(
        description="Join conditions between source and target"
    )
    extraction_columns: list[PrejoinExtractionColumn] = Field(
        default_factory=list, description="Columns extracted from target table"
    )


class LinkColumnMapping(BaseModel):
    """Mapping of link column to source column."""

    link_column_name: str
    link_column_type: str  # business_key, payload, or additional_column
    source_column_name: str
    source_prejoin_target_table: str | None = Field(
        default=None,
        description=(
            "Set when `source_column_name` is not a column of `source_table` but "
            "is brought in by a prejoin from `source_table` to this target table. "
            "`source_column_name` then names the extracted column as it appears in "
            "the stage (the extraction alias, else the target column's physical "
            "name). Omit (or null) for ordinary direct source columns."
        ),
    )
    source_prejoin_target_source_system: str | None = Field(
        default=None,
        description=(
            "Source system of `source_prejoin_target_table`. Omit (or null) when "
            "the prejoin target lives in the same source system as `source_table`; "
            "importers fall back to that system. Ignored when "
            "`source_prejoin_target_table` is null."
        ),
    )
    target_foreign_hashkey: str | None = Field(
        default=None,
        description=(
            "For business_key mappings only: the foreign hashkey (hub hashkey "
            "alias, else hub hashkey name) of the specific link hub reference this "
            "mapping feeds. Disambiguates links that reference the same hub more "
            "than once; ignored for non-business-key columns."
        ),
    )
    target_column_transformation: str | None = Field(
        default=None,
        description=(
            "Optional SQL transformation (hard business rule) applied to the "
            "source column in the stage before the value is hashed. For "
            "business_key mappings this is the transformation of the referenced "
            "hub column; otherwise it is the link column's own transformation."
        ),
    )
    target_column_datatype: str | None = Field(
        default=None,
        description=(
            "Data type of the transformed value, from the same column as "
            "target_column_transformation; the source column's data type when "
            "omitted."
        ),
    )


class LinkSourceHashkeyMapping(BaseModel):
    """
    Mapping of a Link Foreign Hashkey to a Stage Hashkey.

    Defines which hashkey from the source stage is used to populate
    a specific foreign hashkey in the link.
    """

    target_foreign_hashkey: str = Field(
        description="The foreign hashkey in the Link this maps to"
    )
    source_stage_hashkey: str = Field(
        description="The hashkey column in the stage model"
    )


class LinkSourceInfo(BaseModel):
    """Information about source tables feeding a link."""

    source_table: str
    source_system: str
    stage_name: str = Field(description="Stage model name for this source table")
    rsrc_static: str | None = Field(
        default=None,
        description="Static part of the source table's record source, if set",
    )
    columns: list[LinkColumnMapping] = Field(
        default_factory=list, description="Mapped columns from this source table"
    )
    hashkey_mappings: list[LinkSourceHashkeyMapping] = Field(
        default_factory=list,
        description="Mappings from link foreign hashkeys to stage hashkeys",
    )
    source_is_single_batch: bool = Field(
        default=False,
        description="Whether the stage delivers single batches (delivery method)",
    )


class LinkHubReferenceDefinition(BaseModel):
    """Definition of a hub reference in a link."""

    hub_name: str
    hub_hashkey_alias_in_link: str | None = None
    hub_hashkey: str | None = Field(
        None, description="The hub's hash key column (its relationships test's field)"
    )


class LinkDefinition(BaseModel):
    """
    Definition of a Data Vault link.

    Contains all metadata needed to generate link-related artifacts.
    """

    link_name: str
    link_type: str  # "standard" or "non_historized"
    group: str | None = None
    hashkey: HashkeyDefinition = Field(description="Link hashkey definition")
    hub_references: list[LinkHubReferenceDefinition] = Field(
        default_factory=list, description="Hubs connected by this link"
    )
    foreign_hashkeys: list[str] = Field(
        default_factory=list,
        description="Hashkey names from referenced hubs (for datavault4dbt)",
    )
    business_key_columns: list[str] = Field(
        default_factory=list, description="Link column names with type business_key"
    )
    payload_columns: list[str] = Field(
        default_factory=list, description="Payload columns in the link"
    )
    dependent_child_keys: list[str] = Field(
        default_factory=list,
        description=(
            "Dependent child key columns, in order. The link hash key hashes "
            "them after the hubs' keys, and the link selects them: datavault4dbt "
            "lists them in foreign_hashkeys after the hub hash keys"
        ),
    )
    additional_columns: list[str] = Field(
        default_factory=list, description="Additional non-payload columns"
    )
    source_tables: list[LinkSourceInfo] = Field(
        default_factory=list,
        description="Source tables that feed this link with column mappings",
    )
    create_record_tracking_satellite: bool = False
    create_effectivity_satellite: bool = False
    disable_hwm: bool = False
    union_strategy: Literal["all", "distinct"] | None = Field(
        default=None,
        description="Non-historized links: how sources are unioned (None: all)",
    )
    source_is_single_batch: bool = Field(
        default=False,
        description=(
            "Non-historized links: whether every source stage delivers single "
            "batches (delivery method)"
        ),
    )
    effectivity_options: EffectivitySatelliteOptions = Field(
        default_factory=EffectivitySatelliteOptions,
        description="Options of the effectivity satellite, when the link has one",
    )
    description: str | None = None
    output: ModelOutputDef | None = Field(
        None, description="The link's dbt model (None: named link_name, defaults)"
    )
    effectivity_satellite_output: ModelOutputDef | None = Field(
        None, description="The effectivity satellite's model, when the link has one"
    )
    record_tracking_satellite_output: ModelOutputDef | None = Field(
        None,
        description="The record-tracking satellite's model, when the link has one",
    )
    generation_config: LinkGenerationConfig = _generation_config_field()
    column_descriptions: dict[str, ColumnDescriptionDef] = Field(
        default_factory=dict,
        description="Descriptions by link column name, for columns that have one",
    )


# =============================================================================
# Stage Layer Models
# =============================================================================


class PrestageDefinition(BaseModel):
    """A pre-stage: a dbt model of the project that prepares data for a stage.

    Built from a source table of type ``prestage``. The dbt project maintains
    the model; TurboVault generates no file for it, and its stage reads it
    with ``ref()``.
    """

    model_name: str = Field(
        description="Name of the dbt model, e.g. pstg__crm__customer_address"
    )
    table_name: str = Field(description="Name of the pre-stage's source table")
    source_system: str = Field(description="Source system the pre-stage belongs to")
    description: str | None = None
    columns: list[SourceColumnDef] = Field(
        default_factory=list, description="Columns the model provides"
    )


class StageHashkeyDef(BaseModel):
    """
    Hashkey definition within a stage model.

    Represents a hashkey calculation that must be performed in the stage
    for a specific hub or link.
    """

    target_entity: str = Field(description="Target entity name (e.g., 'hub_customer')")
    entity_type: str = Field(
        default="hub", description="Type of entity: 'hub' or 'link'"
    )
    hashkey_name: str = Field(description="Name of the hashkey column")
    business_key_columns: list[str] = Field(
        default_factory=list, description="Source columns used to compute this hashkey"
    )


class StageHashdiffDef(BaseModel):
    """
    Hashdiff definition within a stage model.

    Represents a hashdiff calculation for a satellite.
    """

    satellite_name: str = Field(description="Target satellite name")
    hashdiff_name: str = Field(
        description="Name of the hashdiff column (e.g., 'hd_customer_details')"
    )
    columns: list[str] = Field(
        default_factory=list,
        description="Source columns included in hashdiff calculation",
    )


class KeptHashColumnDef(BaseModel):
    """
    A hash column the stage computes for dbt models outside TurboVault.

    Kept from an imported dbt project (the source table's
    ``kept_hashed_columns``) and written as it is, unless an entity derives a
    column of that name.
    """

    name: str = Field(description="Name of the hash column")
    is_hashdiff: bool = Field(
        default=False, description="A hash diff (else a hash key)"
    )
    columns: list[str] = Field(
        default_factory=list, description="The columns it hashes, in order"
    )
    exclude_columns: bool = Field(
        default=False,
        description="A hash diff of all columns but these (datavault4dbt's exclude_columns)",
    )


class DerivedColumnDef(BaseModel):
    """
    Derived column definition within a stage model.

    A column the stage computes: a derived column defined on the source table,
    a Raw Vault column's transformation, or a satellite column's rename.
    """

    target_column_name: str = Field(description="Name of the column in the stage")
    source_column_name: str = Field(
        description=(
            "The stage column it is computed from. For an expression over "
            "several columns, the first one it reads"
        )
    )
    datatype: str = Field(
        default="",
        description=(
            "Data type of the value. datavault4dbt needs it for an expression "
            "to build ghost records"
        ),
    )
    transformation: str | None = Field(
        None, description="SQL expression computing the value (if any)"
    )
    src_cols_required: list[str] = Field(
        default_factory=list,
        description="Source columns the value is computed from",
    )
    description: str | None = Field(
        default=None, description="Description of a derived column"
    )


class MultiActiveConfig(BaseModel):
    """
    Multi-active satellite configuration for a stage.

    Defines the multi-active key columns and associated parent hashkey.
    """

    multi_active_key: list[str] = Field(
        default_factory=list, description="Column(s) that form the multi-active key"
    )
    main_hashkey_column: str = Field(description="Parent hub/link hashkey column name")


class StageDefinition(BaseModel):
    """
    Definition of a staging model for a source table.

    Aggregates all hashkeys (from hubs and links) and hashdiffs (from satellites)
    that must be computed for this source table.
    """

    stage_name: str
    source_table: str
    source_schema: str
    source_system: str
    dbt_source_name: str | None = Field(
        default=None,
        description=(
            "The name the stage's source_model gives the dbt source: the "
            "source system's dbt_source_name, else its technical name"
        ),
    )
    source_identifier: str | None = Field(
        default=None,
        description=(
            "The warehouse table the stage reads, where it differs from "
            "source_table (the dbt source table's identifier). dbt resolves "
            "it from sources.yml; SQLMesh reads it directly"
        ),
    )
    prestage_model: str | None = Field(
        default=None,
        description=(
            "The pre-stage model the stage reads with ref(), when its source "
            "table is a pre-stage. None: it reads the table as a dbt source"
        ),
    )
    record_source: str | None = None
    load_date: str | None = None
    output: ModelOutputDef | None = Field(
        None, description="The stage's dbt model (None: named stage_name, defaults)"
    )
    description: str | None = Field(
        default=None, description="Description of the source table"
    )

    # Stage options, resolved over table, source system and project
    include_source_columns: bool = Field(
        default=True, description="Whether the stage passes all source columns on"
    )
    enable_ghost_records: bool = Field(
        default=True, description="Whether the stage adds ghost records"
    )
    sequence_column: str | None = Field(
        default=None, description="Column holding the extraction's sequence number"
    )
    missing_columns: list[SourceColumnDef] = Field(
        default_factory=list,
        description="Columns the source no longer has: added with NULL values",
    )

    # Hashkey calculations for hubs
    hashkeys: list[StageHashkeyDef] = Field(
        default_factory=list, description="All hashkeys to compute in this stage"
    )

    # Hashdiff calculations for satellites
    hashdiffs: list[StageHashdiffDef] = Field(
        default_factory=list, description="All hashdiffs to compute in this stage"
    )

    # Hash columns kept for dbt models outside TurboVault
    kept_hashed_columns: list[KeptHashColumnDef] = Field(
        default_factory=list,
        description=(
            "Hash columns no entity derives, kept for dbt models outside "
            "TurboVault (from the source table)"
        ),
    )

    # Prejoins applied in this stage
    prejoins: list[PrejoinDefinitionExport] = Field(
        default_factory=list, description="Prejoins applied in this stage"
    )

    # Multi-active configuration: the table's, else its multi-active satellite's
    multi_active_config: MultiActiveConfig | None = Field(
        None,
        description=(
            "The stage's multi-active setting: the source table's, else taken "
            "from its multi-active satellite"
        ),
    )

    # Derived columns (transformations or renames needed for satellite processing)
    derived_columns: list[DerivedColumnDef] = Field(
        default_factory=list,
        description="Derived columns from satellites with transformations or renamed targets",
    )

    # Source columns
    columns: list[SourceColumnDef] = Field(
        default_factory=list, description="Source columns available in this stage"
    )


# =============================================================================
# Satellite Layer Models
# =============================================================================


class SatelliteColumnDef(BaseModel):
    """Definition of a satellite column."""

    source_column: str = Field(description="Source column physical name")
    target_column_name: str | None = Field(
        None, description="Target column name (if renamed from source)"
    )
    is_multi_active_key: bool = Field(
        default=False, description="Whether this column is part of multi-active key"
    )
    include_in_delta_detection: bool = Field(
        default=True, description="Whether to include in hashdiff calculation"
    )
    hashdiff_sort_order: int | None = Field(
        default=None,
        description=(
            "Position in the hash diff where it differs from the column order. "
            "None: hashed in column order, after the positioned columns"
        ),
    )
    payload_quoting: Literal["", "brackets", "double_quotes", "backticks"] = Field(
        default="",
        description=(
            "Standard satellites: the quotes the payload writes around the name "
            "(a reserved word on the warehouse). Empty: none"
        ),
    )
    target_column_transformation: str | None = Field(
        None, description="Optional transformation expression"
    )
    target_column_datatype: str | None = Field(
        None,
        description=(
            "Data type of the transformed value; the source column's data type "
            "when omitted"
        ),
    )
    description: str | None = Field(
        None, description="The column's own description (None: inherited)"
    )
    source_description: str | None = Field(
        None,
        description="Description of the source column, which applies when it has none",
    )


class SatelliteDefinition(BaseModel):
    """
    Definition of a Data Vault satellite.

    Contains all metadata needed to generate satellite-related artifacts.
    """

    satellite_name: str
    satellite_type: str = Field(
        description="Type: standard, reference, non_historized, or multi_active"
    )
    group: str | None = None
    parent_entity: str = Field(description="Name of parent hub or link")
    parent_entity_type: str = Field(description="Type of parent: 'hub' or 'link'")
    parent_hashkey: str = Field(
        description="Hashkey name of parent hub or link (for datavault4dbt)"
    )
    parent_business_keys: list[str] = Field(
        default_factory=list,
        description="Business key columns of parent (for reference satellites)",
    )
    source_table: str = Field(description="Source table name that feeds this satellite")
    source_system: str = Field(description="Source system name")
    stage_name: str = Field(description="Stage model name that feeds this satellite")
    hashdiff_name: str = Field(
        description="The stage's hash diff column for this satellite"
    )
    hashdiff_alias: str | None = Field(
        None,
        description=(
            "The hash diff column's name inside the satellite, when it differs "
            "from the stage's"
        ),
    )
    columns: list[SatelliteColumnDef] = Field(
        default_factory=list, description="Satellite columns"
    )
    description: str | None = None
    v0_output: ModelOutputDef | None = Field(
        None, description="The satellite's v0 model (None: the v0 naming pattern)"
    )
    v1_output: ModelOutputDef | None = Field(
        None,
        description=(
            "The satellite's v1 view, for the types that have one (generated "
            "when v1 views are on)"
        ),
    )
    generation_config: SatelliteGenerationConfig = _generation_config_field()
    create_v1_view: bool | None = Field(
        None, description="Whether it gets a v1 view; None: the project's setting"
    )
    v1_ledts_alias: str | None = Field(
        None, description="Load end date column of the v1 view (None: the variable)"
    )
    v1_add_is_current_flag: bool = Field(
        True, description="Whether the v1 view adds an is_current flag"
    )
    v1_include_payload: bool = Field(
        True, description="Whether the v1 view includes the payload"
    )
    disable_hwm: bool = Field(
        False, description="Whether it loads without the high-water mark"
    )
    source_is_single_batch: bool = Field(
        False, description="Whether its stage delivers single batches"
    )

    @property
    def hashdiff_column(self) -> str:
        """The hash diff column inside the satellite: its alias, else its name."""
        return self.hashdiff_alias or self.hashdiff_name

    def gets_v1_view(self, project_default: bool) -> bool:
        """Whether the satellite gets a v1 view: its own setting, else the project's.

        Only the types with a load end date view have one.
        """
        if self.satellite_type not in V1_SATELLITE_TYPES:
            return False
        if self.create_v1_view is not None:
            return self.create_v1_view
        return project_default


# =============================================================================
# Project Export (Root Model)
# =============================================================================


# ============================================================================
# REFERENCE TABLE MODELS
# ============================================================================


class ReferenceTableSatelliteAssignment(BaseModel):
    """Satellite assignment for a reference table."""

    satellite_name: str = Field(description="Name of the reference satellite")
    model_name: str | None = Field(
        None, description="The satellite's v1 model, which the reference table reads"
    )
    include_columns: list[str] = Field(
        default_factory=list,
        description="Specific columns to include (if empty, includes all except excluded)",
    )
    exclude_columns: list[str] = Field(
        default_factory=list,
        description="Specific columns to exclude (only used if include_columns is empty)",
    )


class ReferenceTableDefinition(BaseModel):
    """Reference table definition."""

    table_name: str = Field(description="Physical name of the reference table")
    group: str | None = None
    reference_hub_name: str = Field(
        description="Name of the reference hub this table is based on"
    )
    historization_type: str = Field(
        description="Historization strategy: latest, full, or snapshot_based"
    )
    snapshot_control_table: str | None = Field(
        None, description="Snapshot control table name (if snapshot_based)"
    )
    snapshot_logic_column: str | None = Field(
        None, description="Snapshot logic column name (if snapshot_based)"
    )
    satellites: list[ReferenceTableSatelliteAssignment] = Field(
        default_factory=list, description="Reference satellite assignments"
    )
    description: str | None = None
    output: ModelOutputDef | None = Field(
        None, description="The reference table's dbt model (None: named table_name)"
    )
    generation_config: ReferenceTableGenerationConfig = _generation_config_field()


class PITDefinition(BaseModel):
    """Point-in-Time structure definition."""

    pit_name: str = Field(description="Physical name of the PIT structure")
    group: str | None = None
    tracked_entity_type: str = Field(description="Type of tracked entity: hub or link")
    tracked_entity_name: str = Field(description="Name of the tracked hub or link")
    tracked_hashkey: str = Field(description="Hashkey name of the tracked hub or link")
    satellites: list[str] = Field(
        default_factory=list, description="List of satellite names included in the PIT"
    )
    satellite_models: list[str] = Field(
        default_factory=list,
        description=(
            "The models of those satellites the PIT reads: their v0 models, or "
            "their v1 views with reads_satellite_v1 (output only)"
        ),
    )
    reads_satellite_v1: bool = Field(
        default=False,
        description=(
            "The PIT reads the satellites' v1 views, not their v0 models (a "
            "satellite without a v1 view is read as v0)"
        ),
    )
    snapshot_control_name: str = Field(
        description="Name of the snapshot control table (v1)"
    )
    snapshot_logic_column: str = Field(description="Snapshot logic column name")
    dimension_key_column: str | None = Field(
        None, description="Optional dimension key column name"
    )
    pit_type: str | None = Field(None, description="Optional PIT type classification")
    use_snapshot_optimization: bool | None = Field(
        default=None,
        description=(
            "datavault4dbt's snapshot_optimization, written only when set "
            "(None: datavault4dbt's default, off)"
        ),
    )
    custom_record_source: str | None = Field(
        default=None, description="Written as the PIT's custom_rsrc, when set"
    )
    include_business_objects_before_appearance: bool = Field(
        default=False,
        description="Whether to include business keys before first appearance",
    )
    output: ModelOutputDef | None = Field(
        None, description="The PIT's dbt model (None: named pit_name, defaults)"
    )
    generation_config: PITGenerationConfig = _generation_config_field()


# ============================================================================
# SNAPSHOT CONTROL MODELS
# ============================================================================


class SnapshotLogicPattern(BaseModel):
    """Snapshot logic pattern definition."""

    column_name: str = Field(description="Column name for this snapshot logic")
    component: str = Field(
        description="Snapshot component (daily, end_of_week, end_of_month, etc.)"
    )
    duration: int | None = Field(None, description="Duration value (e.g., 1, 7, 30)")
    unit: str | None = Field(
        None, description="Duration unit (DAY, WEEK, MONTH, QUARTER, YEAR)"
    )
    forever: bool = Field(
        default=False, description="If true, snapshots are kept indefinitely"
    )


class SnapshotControlDefinition(BaseModel):
    """
    Snapshot control table definition.

    During dbt generation, this produces two models:
    - `{name}_v0`: The snapshot control table model (base metadata)
    - `{name}_v1`: The snapshot control logic model (logic patterns)
    """

    name: str = Field(
        description=(
            "Name of the snapshot control (e.g., 'control_snap'). May carry a "
            "_v0/_v1 suffix, e.g. 'control_snap_v0', which model names drop"
        )
    )
    start_date: str = Field(description="Overall snapshot start date (YYYY-MM-DD)")
    end_date: str | None = Field(
        default=None,
        description=(
            "Last snapshot date (YYYY-MM-DD). None: the range runs up to the "
            "current date"
        ),
    )
    daily_time: str = Field(description="Daily snapshot execution time (HH:MM:SS)")
    sdts_alias: str | None = Field(
        default=None, description="Name of the snapshot date column, when set"
    )
    v0_maintained_in_dbt: bool = Field(
        default=False,
        description=(
            "The v0 model (the snapshot dates) is maintained in the dbt project: "
            "generation writes only the v1 model, which reads it by name"
        ),
    )
    logic_patterns: list[SnapshotLogicPattern] = Field(
        default_factory=list, description="List of snapshot logic patterns"
    )
    v0_output: ModelOutputDef | None = Field(
        None, description="The control table's model (None: named <base>_v0)"
    )
    v1_output: ModelOutputDef | None = Field(
        None, description="The control logic's model (None: named <base>_v1)"
    )
    generation_config: SnapshotControlGenerationConfig = _generation_config_field()

    @property
    def base_name(self) -> str:
        """The name without a _v0/_v1 suffix: 'control_snap_v0' -> 'control_snap'."""
        return self.name.removesuffix("_v0").removesuffix("_v1")

    @property
    def v0_name(self) -> str:
        """
        Model name of the snapshot control table: its stored name, else
        ``<base>_v0``.

        Used for the base snapshot control model that contains
        start_date, end_date, and daily_time configuration.
        """
        if self.v0_output is not None:
            return self.v0_output.model_name
        return f"{self.base_name}_v0"

    @property
    def v1_name(self) -> str:
        """
        Model name of the snapshot control logic: its stored name, else
        ``<base>_v1``.

        Used for the model that implements the logic patterns
        (daily, weekly, monthly, etc. snapshot windows).
        """
        if self.v1_output is not None:
            return self.v1_output.model_name
        return f"{self.base_name}_v1"


# ============================================================================
# PROJECT EXPORT MODEL
# ============================================================================


class ProjectExport(BaseModel):
    """
    Complete export of a Data Vault project.

    Contains all definitions needed to generate target artifacts.
    """

    project_name: str
    project_description: str | None = None
    generated_at: datetime = Field(default_factory=datetime.now)

    # Configuration
    stage_schema: str | None = None
    rdv_schema: str | None = None
    bdv_schema: str | None = None

    # Export configuration
    export_sources: bool = True
    generate_tests: bool = True
    generate_dbml: bool = False

    # Definitions
    sources: list[SourceSystemDef] = Field(
        default_factory=list, description="Source system definitions"
    )
    hubs: list[HubDefinition] = Field(
        default_factory=list, description="Hub definitions"
    )
    prestages: list[PrestageDefinition] = Field(
        default_factory=list, description="Pre-stage model definitions"
    )
    stages: list[StageDefinition] = Field(
        default_factory=list, description="Stage model definitions"
    )
    satellites: list[SatelliteDefinition] = Field(
        default_factory=list, description="Satellite definitions"
    )
    links: list[LinkDefinition] = Field(
        default_factory=list, description="Link definitions"
    )

    snapshot_controls: list[SnapshotControlDefinition] = Field(
        default_factory=list, description="Snapshot control definitions"
    )

    reference_tables: list[ReferenceTableDefinition] = Field(
        default_factory=list, description="Reference table definitions"
    )

    pits: list[PITDefinition] = Field(
        default_factory=list, description="PIT structure definitions"
    )
