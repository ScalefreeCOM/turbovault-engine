---
sidebar_position: 9
sidebar_label: Backend Data Model
title: Backend Data Model
---

# Domain Model

This document describes the **logical domain model** for the TurboVault Engine. It is the blueprint for the Django ORM models and is intended to remain stable so that:

- the **CLI-based Engine** and
- future **front-end applications**

can share the same core data structures.

The focus here is on **entities, fields, relationships, and semantics**, not on exact Django field types or implementation details.

> **See also:** [Architecture Overview](../01_introduction/02_architecture.md) explains how these entities are used by the service and CLI layers at runtime.

---

## 1. Conventions

- **identifier** — Logical primary key type (e.g. `UUID`, `BIGINT`, or similar). In Django this will typically be a `UUIDField` or `BigAutoField`.
- **string** — Text field (e.g. `CharField` / `TextField` depending on length).
- **int** — Integer number.
- **boolean** — True/False.
- **date / time** — Date-only / time-only fields.
- **list[...]** — Represents a multi-value relationship. In relational / Django terms this will be implemented as:

  - a many-to-many relation, or
  - a helper table providing multiple rows (depending on the specific case).
- **FK** (Foreign Key) — References another table’s primary key.

> **Note on Project scoping:**
> Conceptually, **all DV-related entities are scoped to a `Project`**.
> To avoid clutter, `project_id` is not repeated in every table definition below, but in the actual implementation most tables will have a foreign key to `Project`.

---

## 2. Project

### 2.1 `Project`

Represents a full modeling context (e.g. a specific Data Vault implementation or customer/domain).

| Field       | Type       | Required | Description                                               |
| ----------- | ---------- | -------- | --------------------------------------------------------- |
| project_id  | identifier | PK       | Unique identifier for the project.                        |
| name        | string     | ✓       | Human-readable name of the project.                       |
| description | string     |          | Optional longer description of the project.               |
| config      | JSON       |          | Optional JSON for project-level configuration parameters. |
| created_at  | datetime   | ✓       | Timestamp when the project was created.                   |
| updated_at  | datetime   | ✓       | Timestamp when the project was last updated.              |

**Relationships**

- A `Project` is the **parent** for:
  - `source_system`, `source_table`, `source_column`
  - `hub`, `hub_column`, `hub_source_mapping`
  - `link`, `link_column`, `link_source_mapping`, `link_hub_source_mapping`
  - `prejoin_definition`, `prejoin_extraction_column`
  - `satellite`, `satellite_column`
  - `snapshot_control_table`, `snapshot_control_logic`
  - `reference_table`, `reference_table_satellite_assignment`
  - `pit`
  - `GeneratedArtifact` (documented separately in generation docs)

---

## 3. Source Metadata

These tables represent the **upstream source systems** and their physical schemas.

### 3.1 `source_system`

Describes a source system: a human-readable name, unique in the project, and the schema (and database)
its tables live in. Several systems may share a schema, as several dbt sources may; generation writes a
dbt source per system.

| Field            | Type       | Required | Description                                   |
| ---------------- | ---------- | -------- | --------------------------------------------- |
| source_system_id | identifier | PK       | Unique identifier of the source system.       |
| project_id       | identifier | ✓ (FK)  | FK to `Project` (scopes the source system). |
| schema_name      | string     | ✓       | Schema name in the source system.             |
| database_name    | string     |          | Optional database name (if applicable).       |
| name             | string     | ✓       | Human-readable name for this source system; unique in the project. |
| description      | string     |          | Optional description of the source system.    |
| record_source_value | string  |          | Record source of the system's tables that set none. |
| static_part_of_record_source | string |   | Static part of the record source of the system's tables that set none. |
| load_date_value  | string     |          | Load date of the system's tables that set none. |
| include_source_columns | boolean |       | Stage option of the system's tables that set none (see [Stage options](#stage-options)). Empty: the project's. |
| enable_ghost_records | boolean |         | Stage option of the system's tables that set none. Empty: the project's. |
| delivery_method  | string     |          | `single_batch` or `multi_batch`, for the system's tables that set none (see [Delivery method](#delivery-method)). Empty: the project's. |
| dbt_source_name  | string     |          | The dbt source's name where the dbt project spells it otherwise than the lowercase name TurboVault derives (`Webshop` for the system `Webshop`). Written as the source's `name:`, the stages' `source_model` and prejoins' `src_name`. Set by the dbt import (spec D48). |
| sources_file     | string     |          | The file the dbt source is written into, relative to the dbt project (`models/sources/webshop.yml`). Systems naming the same file share it. Empty: TurboVault's sources folder and `source__<name>.yml`. |
| dbt_properties   | object     |          | Further properties of the dbt source (freshness, loader, meta, `config:`, ...), written into its entry as stored. Set by the dbt import. |
| created_at       | datetime   | ✓       | Timestamp when the record was created.        |
| updated_at       | datetime   | ✓       | Timestamp when the record was last updated.   |

**Relationships**

- A `source_system` **has many** `source_table` records.

---

### 3.2 `source_table`

Represents a table within a source system and includes DV-related config. Most
are physical tables of the source system; a **pre-stage** is a dbt model that
prepares data for its stage (see [Pre-stages](#35-pre-stages)).

| Field                        | Type       | Required | Description                                                         |
| ---------------------------- | ---------- | -------- | ------------------------------------------------------------------- |
| source_table_id              | identifier | PK       | Unique identifier of the source table.                              |
| project_id                   | identifier | ✓ (FK)  | FK to `Project`.                                                  |
| source_system_id             | identifier | ✓ (FK)  | FK to `source_system.source_system_id`.                           |
| physical_table_name          | string     | ✓       | Physical name of the table in the source system (e.g.`CUSTOMER`). For a pre-stage, the name its model and stage are named after. |
| table_type                   | string     | ✓       | `physical` (default): a table of the source system, read as a dbt source. `prestage`: a model of the dbt project, read with `ref()`; the dbt project maintains it. |
| generate_stage               | boolean    | ✓       | Whether generation writes a stage for the table (default on). Off: the table is only declared, in `sources.yml`, e.g. a dbt source only a pre-stage or a prejoin reads; nothing may load from it. |
| reads                        | relation   |          | For a pre-stage: the source tables its model reads, directly or through other models of the dbt project (lineage). The other side is `read_by`. |
| alias                        | string     |          | Optional alias used in generated code/dbt models.                   |
| record_source_value          | string     |          | The stage's `rsrc`: a column name, SQL, or fixed text after a `!` (e.g. `!CRM`). Empty inherits (see below). |
| static_part_of_record_source | string     |          | The part of the record source that stays the same across loads, as an SQL `LIKE` pattern (e.g. `SAP/Accounts/%`). Written as the `rsrc_static` of the hubs and links the table loads. Empty inherits. |
| load_date_value              | string     |          | The stage's `ldts`: a column name or SQL expression (e.g. `sysdate()`). Empty inherits (see below). |
| include_source_columns       | boolean    |          | Whether the stage passes all source columns on (datavault4dbt `include_source_columns`). Empty inherits (see [Stage options](#stage-options)). |
| enable_ghost_records         | boolean    |          | Whether the stage adds ghost records. Empty inherits. |
| sequence_column              | string     |          | Column holding a sequence number from the extraction (datavault4dbt `sequence`). |
| delivery_method              | string     |          | `single_batch` or `multi_batch`. Empty inherits (see [Delivery method](#delivery-method)). |
| multi_active_key             | list[string] |        | The table is multi-active: the columns that tell a key's rows apart (datavault4dbt `multi_active_config.multi_active_key`). Empty: taken from the table's multi-active satellite. See [Multi-active tables](#multi-active-tables). |
| multi_active_main_hashkey    | string     |          | The hash key the multi-active rows belong to (`main_hashkey_column`). Empty: the multi-active satellite's parent hash key. |
| kept_hashed_columns          | object     |          | Hash columns the stage computes for dbt models outside TurboVault, in datavault4dbt's `hashed_columns` format. Set by the dbt import (spec D41); written into the stage after the entities' hash columns, unless an entity computes a column of that name. |
| identifier                   | string     |          | The warehouse table dbt reads for it, where its name differs (dbt's `identifier`). |
| dbt_properties               | object     |          | Further properties of the dbt source table (freshness, `loaded_at_query`, meta, tags, `config:`, ...), written into its `sources.yml` entry as stored. Set by the dbt import (spec D48). |
| data_tests                   | list       |          | The table's tests in `sources.yml`, entries as dbt's `data_tests` lists them. |
| description                  | string     |          | Optional description; written to `sources.yml` (none without one) and the stage's model YAML. |
| created_at                   | datetime   | ✓       | Timestamp when the record was created.                              |
| updated_at                   | datetime   | ✓       | Timestamp when the record was last updated.                         |

**Relationships**

- `source_table` **belongs to** one `source_system`.

**Inherited values**

A table that leaves `record_source_value`, `static_part_of_record_source` or
`load_date_value` empty inherits it: from its `source_system`, then from the
project (`default_record_source_value`, `default_static_part_of_record_source`
and `default_load_date_value` in `config.yml`, or the values Studio passes).
With nothing set anywhere, the record source is the source system's name as
fixed text (`!CRM`), the load date is `sysdate()`, and there is no static part.

Values may hold `[[ source_system ]]` and `[[ source_table ]]`, filled in per
table: `![[ source_system ]].[[ source_table ]]` gives `!CRM.CUSTOMER`.

datavault4dbt reads a record source or load date that starts with `!` as fixed
text, one that contains `(` and `)`, `::` or `||` (or is wrapped in `'…'`) as
SQL, and anything else as a column name.

**Stage options**

`include_source_columns` and `enable_ghost_records` inherit like the values
above: table, then source system, then the project (`include_source_columns`
and `enable_ghost_records` in `config.yml`, both `true` by default). The stage
writes an option only where it differs from datavault4dbt's default (`true`),
so projects that set nothing generate as before. `sequence_column` is per table
only.

**Delivery method**

`single_batch`: each load of the table holds at most one version per key (a
full extract per run, for example); `multi_batch`: a load may hold several.
The value inherits like the stage options (table, source system, project's
`delivery_method`, default `multi_batch`). It takes effect only with the
project's `use_delivery_method` switch (default off): then models loading only
single-batch data use datavault4dbt's faster single-batch logic
(`source_is_single_batch: true`): standard, multi-active, non-historized and
reference satellites from their stage; non-historized links when every source
is single-batch; effectivity satellites from the stage they read.

**Multi-active tables**

A stage of a multi-active table holds several rows per key and load
(datavault4dbt `multi_active_config`). The stage gets the setting from
`multi_active_key` and `multi_active_main_hashkey`; what they leave empty comes
from the table's first multi-active satellite (by name): its columns marked
`is_multi_active_key`, in column order, and its parent's hash key (a hub's or a
link's). The stage is multi-active only when both are known. The main hash key
must be one the stage computes (`validate.stage.missing_hashkey`).

- `source_table` **has many** `source_column`.
- `prejoin_definition` references `source_table` as source and target.

---

### 3.3 `source_column`

Represents a single column in a source table.

| Field                       | Type       | Required | Description                                  |
| --------------------------- | ---------- | -------- | -------------------------------------------- |
| source_column_id            | identifier | PK       | Unique identifier of the source column.      |
| source_table_id             | identifier | ✓ (FK)  | FK to `source_table.source_table_id`.      |
| source_column_physical_name | string     | ✓       | Physical column name in the source table.    |
| source_column_datatype      | string     | ✓       | Logical or physical data type of the column. |
| description                 | string     |          | Optional description. Raw Vault columns loaded from this column inherit it unless they set their own (see [Descriptions](#descriptions)). |
| is_missing                  | boolean    | ✓        | The source no longer has the column (default `false`). The stage adds it with NULL values of its data type (datavault4dbt `missing_columns`), so mappings, hash diffs and payloads keep working; `sources.yml` leaves it out. |
| data_tests                  | list       |          | The column's tests in `sources.yml`, entries as dbt lists them. With the setting `source_columns: described`, `sources.yml` lists only the columns with a description or a test. |
| created_at                  | datetime   | ✓       | Timestamp when the record was created.       |
| updated_at                  | datetime   | ✓       | Timestamp when the record was last updated.  |

**Relationships**

- `source_column` **belongs to** one `source_table`.
- Used in:
  - `hub_source_mapping`
  - `link_source_mapping`
  - `link_hub_source_mapping`
  - `prejoin_definition`
  - `prejoin_extraction_column`
  - `satellite_column`

---

### 3.4 `derived_column`

A column the stage computes with a SQL expression instead of reading it from
the source table, e.g. `TRIM(C_FIRST) || ' ' || TRIM(C_LAST)`. It is defined
once on its source table and mapped like any other column of it: hub business
keys, link keys and payload, satellite payload.

| Field             | Type       | Required | Description |
| ----------------- | ---------- | -------- | ----------- |
| derived_column_id | identifier | PK       | Unique identifier of the derived column. |
| project_id        | identifier | ✓ (FK)   | FK to `Project`. |
| source_table_id   | identifier | ✓ (FK)   | FK to the `source_table` whose stage computes it. |
| column_name       | string     | ✓        | Name of the column in the stage. Unique per table; must not match a prejoined column of the table. It may match a source column of the table: it then shadows it (below). |
| expression        | string     | ✓        | SQL in the target platform's dialect. It may read the table's columns and its prejoined columns, and may use dbt Jinja (`{{ var('x') }}`). |
| datatype          | string     |          | Data type of the value. datavault4dbt needs it to build ghost records for an expression; generation warns (`validate.stage.derived_column_no_datatype`) without one. |
| description       | string     |          | Optional description, inherited by Raw Vault columns loaded from it. |
| created_at        | datetime   | ✓        | Timestamp when the record was created. |
| updated_at        | datetime   | ✓        | Timestamp when the record was last updated. |

In the generated stage it is an entry under `derived_columns`, computed after
prejoins and before hashing, so it can be a business key. datavault4dbt
computes all derived columns in one `SELECT`, so one can't read another: a
transformation or a renamed satellite column over a derived column inlines its
expression instead. `src_cols_required` lists the table's columns the
expression reads.

**Shadowing a source column.** A derived column named like a source column of
its table (e.g. `C_NAME` with `TRIM(C_NAME)`) shadows it: datavault4dbt's stage
replaces the source column with the derived value. Everything that maps the
source column then reads the derived value, and a hub or link transformation
of it builds on that value (`UPPER((TRIM(C_NAME)))`). The source column stays
in the metadata: the expression reads it.

**Relationships**

- `derived_column` **belongs to** one `source_table`.
- It has a `staging_column` (the third kind, next to a source column and a
  prejoin extraction), through which it is mapped.

---

### 3.5 Pre-stages

Some data can't be loaded into the Raw Vault straight from its source table:
JSON has to be parsed, a table pivoted or unpivoted, rows deduplicated. Derived
columns and prejoins compute values within one row of the stage; anything more
needs a model of its own before the stage. That is a pre-stage: a
`source_table` with `table_type = prestage`.

The model belongs to the dbt project and its developers, not to TurboVault:
TurboVault stores no SQL for it and generates no file. A pre-stage only
describes the model's output, so the Raw Vault can be mapped onto it.

The source tables the model reads are the pre-stage's `reads`. Without a stage
of their own (`generate_stage` off), they stay declared in `sources.yml`, so
the model's `source()` calls resolve.

A pre-stage is a source table in every other respect. It belongs to a source
system, has columns (the model's output, declared like any table's), a record
source and load date, derived columns and prejoins, and hubs, links and
satellites map its columns. It gets a stage like any table, which reads the
pre-stage model with `ref()` instead of a dbt source. A prejoin onto a
pre-stage reads it the same way (`ref_model`).

| | Name | Where |
| - | ---- | ----- |
| Pre-stage model (the dbt project's own) | `pstg__<system>__<table>` | Anywhere in the dbt project; `models/15_prestaging/` gets the staging layer's settings |
| Its stage (generated) | `stg__<system>__<table>` | `models/20_staging/<system>/`, as for any table |

Consequences:

- **Generate into the dbt project.** The stage's `ref()` only resolves in the
  dbt project that contains the model. Every dbt generation warns once per
  pre-stage (`render.prestage.maintained_in_dbt`).
- **The `15_prestaging` layer.** When the project has pre-stages,
  `dbt_project.yml` configures `models/15_prestaging/` with the staging layer's
  schema and materialization, as views where the staging layer is ephemeral:
  datavault4dbt's stage reads its input's columns from the database, where an
  ephemeral model doesn't exist. Models placed there get these settings; a
  model's own `config()` takes precedence.
- **Inputs keep their stages.** TurboVault doesn't know what a pre-stage's
  model reads, so the tables it reads get a stage like any other.
- **dbt only.** SQLMesh output can't read a dbt model: it skips pre-stages,
  their stages and what loads from them, with a warning.

Only the JSON export carries pre-stages. Other import formats (Excel, SQLite,
IRiS, the `source_metadata` format of database imports) have no place for them,
so they leave the project's pre-stages untouched, and `replace_all` imports
from them keep pre-stages and the systems holding them.

---

### Descriptions

Source systems, tables and columns, derived columns, hubs, links, satellites,
reference tables and the columns of hubs, links and satellites all have an
optional `description`. They are written to the generated dbt docs
(`sources.yml`, the stage's and each model's YAML) and to DBML notes; without
one, generation keeps its default text.

A hub, link or satellite column without its own description takes the one of
the column it is loaded from: its source column, prejoined column or derived
column (for a hub column, the primary source first). The JSON export carries
both, as `description` and `source_description`; only `description` is read
back, so an inherited description stays inherited.

Imports only write a description the source supplies. Formats without a place
for them (Excel, SQLite, IRiS) leave the project's untouched, and the
`source_metadata` format of database imports carries table and column
comments.

---

## 4. Hubs & Hub Mappings

These tables define DV hubs and how they map to source data.

### 4.1 `hub`

Defines a Data Vault hub entity.

| Field                            | Type       | Required | Description                                                            |
| -------------------------------- | ---------- | -------- | ---------------------------------------------------------------------- |
| hub_id                           | identifier | PK       | Unique identifier of the hub.                                          |
| project_id                       | identifier | ✓ (FK)  | FK to `Project`.                                                     |
| hub_physical_name                | string     | ✓       | Physical name of the hub (e.g.`hub_customer`).                       |
| hub_type                         | string     | ✓       | `standard` (default) or `reference`.                               |
| hub_hashkey_name                 | string     |          | Name of the hub hashkey column (used only if `hub_type = standard`). |
| create_record_tracking_satellite | boolean    | ✓       | If true, a record-tracking satellite should be generated for this hub. |
| create_effectivity_satellite     | boolean    | ✓       | If true, an effectivity satellite should be generated for this hub.    |
| disable_hwm                      | boolean    | ✓       | Load without the high-water mark: every run reads all of the stage (datavault4dbt `disable_hwm`; default `false`). |
| effectivity_is_active_alias      | string     |          | Name of the effectivity satellite's `is_active` column. Empty: datavault4dbt's default. |
| effectivity_disable_hwm          | boolean    | ✓       | The effectivity satellite loads without the high-water mark (default `false`). |
| effectivity_additional_columns   | list       |          | Further stage columns the effectivity satellite carries. |
| description                      | string     |          | Optional description, written to the hub's model YAML.                 |
| created_at                       | datetime   | ✓       | Timestamp when the record was created.                                 |
| updated_at                       | datetime   | ✓       | Timestamp when the record was last updated.                            |

**Relationships**

- `hub` **has many** `hub_column`.
- `hub` is referenced by:
  - `link.hub_references` (only standard hubs).
  - `satellite.parent_entity_id` (when parent is a hub).
  - `reference_table.reference_hub_id`.
  - `pit.tracked_entity_id` (when tracking a hub).

---

### 4.2 `hub_column`

Describes columns within a hub.

| Field         | Type       | Required | Description                                                                                |
| ------------- | ---------- | -------- | ------------------------------------------------------------------------------------------ |
| hub_column_id | identifier | PK       | Unique identifier of the hub column.                                                       |
| hub_id        | identifier | ✓ (FK)  | FK to `hub.hub_id`.                                                                      |
| column_name   | string     | ✓       | Logical/target column name in the hub.                                                     |
| column_type   | string     | ✓       | `business_key` (default for standard hubs), `additional_column`, or `reference_key`. |
| target_column_transformation | string |    | Optional transformation expression (hard business rule) applied to the mapped source column in the stage, before the business key is hashed. Supports the `[[source_column]]` placeholder. |
| target_column_datatype | string |  | Data type of the transformed value, needed by datavault4dbt for an expression. Defaults to the source column's data type. |
| description   | string     |          | Optional description; inherits the source column's when empty. |
| sort_order    | int        | ✓       | Sorting index to define ordering of hub columns.                                           |
| created_at    | datetime   | ✓       | Timestamp when the record was created.                                                     |
| updated_at    | datetime   | ✓       | Timestamp when the record was last updated.                                                |

**Relationships**

- `hub_column` **belongs to** a `hub`.
- Used in:
  - `hub_source_mapping.hub_column_id`.
  - `link_hub_source_mapping.standard_hub_column_id`.

---

### 4.3 `hub_source_mapping`

Maps hub columns to source columns.

| Field                 | Type       | Required | Description                                                                             |
| --------------------- | ---------- | -------- | --------------------------------------------------------------------------------------- |
| hub_source_mapping_id | identifier | PK       | Unique identifier of the hub-to-source mapping row.                                     |
| hub_column_id         | identifier | ✓ (FK)  | FK to `hub_column.hub_column_id`.                                                     |
| source_column_id      | identifier | ✓ (FK)  | FK to `source_column.source_column_id`.                                               |
| is_primary_source     | boolean    | ✓       | Indicates if this mapping is the primary source for the hub (only one per hub allowed). |
| stage_hashkey_name    | string     |          | The stage's hash key column this mapping loads, when it differs from the hub's hash key. Role-playing: one stage loads the hub twice (a commit's author and committer); mappings of one table with different hash keys become separate `source_models` entries with `hk_column`, and the stage computes each hash key. |
| created_at            | datetime   | ✓       | Timestamp when the record was created.                                                  |
| updated_at            | datetime   | ✓       | Timestamp when the record was last updated.                                             |

**Relationships**

- `hub_source_mapping` **belongs to**:
  - one `hub_column`,
  - one `source_column`.

---

## 5. Links & Link Mappings

These tables define DV links and how they map to sources/hubs.

### 5.1 `link`

Defines a Data Vault link entity.

| Field              | Type       | Required | Description                                                  |
| ------------------ | ---------- | -------- | ------------------------------------------------------------ |
| link_id            | identifier | PK       | Unique identifier of the link.                               |
| project_id         | identifier | ✓ (FK)  | FK to `Project`.                                           |
| group_id           | identifier | (FK)     | FK to `Group` (optional).                                  |
| link_physical_name | string     | ✓       | Physical name of the link (e.g.`link_customer_order`).     |
| link_hashkey_name  | string     | ✓       | Name of the link hashkey column (e.g.`lk_customer_order`). |
| link_type          | string     | ✓       | `standard` or `non-historized`.                          |
| description        | string     |          | Optional description, written to the link's model YAML.      |
| create_record_tracking_satellite | boolean | ✓ | If true, a record-tracking satellite is generated for this link. |
| create_effectivity_satellite | boolean | ✓ | If true, an effectivity satellite is generated for this link (default `false`). It tracks the link's hash key in its first source's stage. |
| disable_hwm        | boolean    | ✓        | Load without the high-water mark (default `false`). |
| union_strategy     | string     |          | Non-historized links: `all` or `distinct`, how their sources are unioned. Empty: datavault4dbt's default (`all`). |
| effectivity_is_active_alias, effectivity_disable_hwm, effectivity_additional_columns | | | As on `hub`, for the link's effectivity satellite. |
| created_at         | datetime   | ✓       | Timestamp when the record was created.                       |
| updated_at         | datetime   | ✓       | Timestamp when the record was last updated.                  |

**Relationships**

- `link` **has many** `link_hub_references` (defining which hubs it connects).
- `link` **has many** `link_column`, `link_source_mapping`, `link_hub_source_mapping`.
- `link` is referenced by:
  - `satellite.parent_entity_id` (when parent is a link).
  - `pit.tracked_entity_id` (when tracking a link).

---

### 5.2 `link_hub_references`

Defines the hubs referenced by a link. Replaces the list field in `link`.

| Field                     | Type       | Required | Description                                                                      |
| ------------------------- | ---------- | -------- | -------------------------------------------------------------------------------- |
| link_hub_reference_id     | identifier | PK       | Unique identifier for the link-to-hub reference.                                 |
| link_id                   | identifier | ✓ (FK)  | FK to `link.link_id`.                                                          |
| hub_id                    | identifier | ✓ (FK)  | FK to `hub.hub_id`.                                                            |
| hub_hashkey_alias_in_link | string     |          | Alias for the hub hashkey in the link. Default should be the hub's hashkey name. |
| sort_order                | integer    |          | Order of appearance in the link. Lower values appear first.                      |
| created_at                | datetime   | ✓       | Timestamp when the record was created.                                           |
| updated_at                | datetime   | ✓       | Timestamp when the record was last updated.                                      |

**Relationships**

- `link_hub_references` **belongs to** one `link` and one `hub`.
- Used in `link_hub_source_mapping.link_hub_reference_id`.

---

### 5.3 `link_column`

Describes columns in a link (payload or additional).

| Field          | Type       | Required | Description                                                     |
| -------------- | ---------- | -------- | --------------------------------------------------------------- |
| link_column_id | identifier | PK       | Unique identifier of the link column.                           |
| link_id        | identifier | ✓ (FK)  | FK to `link.link_id`.                                         |
| column_name    | string     | ✓       | Logical/target column name in the link.                         |
| column_type    | string     | ✓       | `payload`, `additional_column`, or `dependent_child_key`. |
| target_column_transformation | string |  | Optional transformation expression (hard business rule) applied to the mapped source column in the stage. For `dependent_child_key` columns this happens before the link hashkey is computed. Supports the `[[source_column]]` placeholder. |
| target_column_datatype | string |  | Data type of the transformed value, needed by datavault4dbt for an expression. Defaults to the source column's data type. |
| description    | string     |          | Optional description; inherits the source column's when empty.  |
| sort_order     | integer    |          | Order of appearance. Lower values appear first.                 |
| created_at     | datetime   | ✓       | Timestamp when the record was created.                          |
| updated_at     | datetime   | ✓       | Timestamp when the record was last updated.                     |

**Relationships**

- `link_column` **belongs to** a `link`.
- Used in `link_source_mapping`.

---

### 5.4 `link_source_mapping`

Maps link columns to source columns.

| Field                  | Type       | Required | Description                                  |
| ---------------------- | ---------- | -------- | -------------------------------------------- |
| link_source_mapping_id | identifier | PK       | Unique identifier for a link column mapping. |
| link_column_id         | identifier | ✓ (FK)  | FK to `link_column.link_column_id`.        |
| source_column_id       | identifier | ✓ (FK)  | FK to `source_column.source_column_id`.    |
| created_at             | datetime   | ✓       | Timestamp when the record was created.       |
| updated_at             | datetime   | ✓       | Timestamp when the record was last updated.  |

**Relationships**

- `link_source_mapping` **belongs to**:
  - one `link_column`,
  - one `source_column`.

---

### 5.5 `link_hub_source_mapping`

Defines how link hub keys are derived from source data.

| Field                        | Type       | Required | Description                                                                                                        |
| ---------------------------- | ---------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
| link_hub_source_mapping_id   | identifier | PK       | Unique identifier for a link hub mapping.                                                                          |
| link_hub_reference_id        | identifier | ✓ (FK)  | FK to `link_hub_references.link_hub_reference_id`.                                                               |
| standard_hub_column_id       | identifier | ✓ (FK)  | FK to `hub_column.hub_column_id` (must be a hub column of a standard hub).                                       |
| source_column_id             | identifier |          | FK to `source_column.source_column_id` when mapping directly from a source column.                               |
| prejoin_extraction_column_id | identifier |          | FK to `prejoin_extraction_column.prejoin_extraction_column_id` when mapping from a pre-joined extraction column. |
| created_at                   | datetime   | ✓       | Timestamp when the record was created.                                                                             |
| updated_at                   | datetime   | ✓       | Timestamp when the record was last updated.                                                                        |

> **Constraint:** Either `(source_column_id)` must be set **or** `(prejoin_extraction_column_id)` must be set, but **not both**.
> This expresses “direct from source” vs. “via pre-join extraction”.

**Relationships**

- `link_hub_source_mapping` **belongs to**:
  - one `link_hub_references` (replacing direct link FK),
  - one `hub_column` (as the hub key column),
  - either one `source_column` or one `prejoin_extraction_column`.

---

## 6. Prejoin Definitions

These tables model pre-join logic between source tables, which can be used to derive additional mapping columns.

### 6.1 `prejoin_definition`

Defines a pre-join relationship between two source tables.

| Field                              | Type       | Required | Description                                                               |
| ---------------------------------- | ---------- | -------- | ------------------------------------------------------------------------- |
| prejoin_id                         | identifier | PK       | Unique identifier of the pre-join.                                        |
| project_id                         | identifier | ✓ (FK)  | FK to `Project`.                                                        |
| source_table_id                    | identifier | ✓ (FK)  | Source-side table ID (FK to `source_table.source_table_id`).            |
| prejoin_condition_source_column_id | identifier | ✓ (FK)  | FK to `source_column.source_column_id` for the source-side join column. |
| prejoin_target_table_id            | identifier | ✓ (FK)  | Target-side table ID (FK to `source_table.source_table_id`).            |
| prejoin_condition_target_column_id | identifier | ✓ (FK)  | FK to `source_column.source_column_id` for the target-side join column. |
| prejoin_operator                   | string     | ✓       | Logical operator used to combine conditions, e.g.`AND` or `OR`.       |
| created_at                         | datetime   | ✓       | Timestamp when the record was created.                                    |
| updated_at                         | datetime   | ✓       | Timestamp when the record was last updated.                               |

**Relationships**

- `prejoin_definition` **belongs to** a `Project`.
- References two `source_table` entries (source and target).
- References two `source_column` entries (source and target columns).

---

### 6.2 `prejoin_extraction_column`

Defines which columns are extracted from a pre-joined target table.

| Field                        | Type       | Required | Description                                                                                                     |
| ---------------------------- | ---------- | -------- | --------------------------------------------------------------------------------------------------------------- |
| prejoin_extraction_column_id | identifier | PK       | Unique identifier of the pre-join extraction column.                                                            |
| prejoin_id                   | identifier | ✓ (FK)  | FK to `prejoin_definition.prejoin_id`.                                                                        |
| prejoin_source_column_id     | identifier | ✓ (FK)  | FK to `source_column.source_column_id`; must be a column from `prejoin_definition.prejoin_target_table_id`. |
| prejoin_target_column_alias  | string     |          | optional, will only influence dbt stage column names. Will overwrite physical column name.                     |
| created_at                   | datetime   | ✓       | Timestamp when the record was created.                                                                          |
| updated_at                   | datetime   | ✓       | Timestamp when the record was last updated.                                                                     |

**Relationships**

- `prejoin_extraction_column` **belongs to** a `prejoin_definition`.
- `prejoin_extraction_column` is referenced by `link_hub_source_mapping.prejoin_extraction_column_id`.

---

## 7. Satellites & Satellite Columns

Satellites capture descriptive attributes and additional logic.

### 7.1 `satellite`

Represents a Data Vault satellite attached to either a hub or a link.

| Field                   | Type       | Required | Description                                                                                                                                                           |
| ----------------------- | ---------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| satellite_id            | identifier | PK       | Unique identifier of the satellite.                                                                                                                                   |
| project_id              | identifier | ✓ (FK)  | FK to `Project`.                                                                                                                                                    |
| satellite_physical_name | string     | ✓       | Physical name of the satellite (e.g.`sat_customer_details`).                                                                                                        |
| parent_entity_id        | identifier | ✓       | Identifier of the parent entity (hub or link).                                                                                                                        |
| satellite_type          | string     | ✓       | `standard` (default for standard hub & link), `reference` (default for reference hub), `non-historized` (default for non-historized link), or `multi-active`. |
| description             | string     |          | Optional description, written to the satellite's model YAML. |
| hashdiff_name           | string     |          | The stage's hash diff column for this satellite. Empty: the project's `hashdiff_naming` pattern. Not for non-historized satellites. |
| hashdiff_alias          | string     |          | The hash diff column's name inside the satellite when it differs from the stage's, e.g. one uniform `hashdiff` in every satellite (datavault4dbt `src_hashdiff: {source_column, alias}`). The v1 view reads the alias. |
| create_v1_view          | boolean    |          | Whether the satellite gets a v1 view (load end dates). Empty: the project's `generate_satellite_v1_views`. Standard, multi-active and reference satellites only. |
| v1_ledts_alias          | string     |          | The v1 view's load end date column (`ledts_alias`). Empty: datavault4dbt's variable. |
| v1_add_is_current_flag  | boolean    | ✓        | Whether the v1 view adds an `is_current` flag (default `true`, as always generated; a dbt import takes datavault4dbt's default, `false`, for a view that leaves it out). |
| v1_include_payload      | boolean    | ✓        | Whether the v1 view of a standard satellite includes the payload (default `true`). |
| created_at              | datetime   | ✓       | Timestamp when the record was created.                                                                                                                                |
| updated_at              | datetime   | ✓       | Timestamp when the record was last updated.                                                                                                                           |

> In implementation, `parent_entity_id` will likely be paired with a `parent_entity_type` field (e.g. `hub` / `link`) or modeled via two separate FKs to `hub` and `link` with constraints.

Two satellites of one stage may name the same hash diff only if they hash the
same columns (`validate.stage.duplicate_hashdiff`). A reference table reads its
satellites' v1 views; generation warns when one has none
(`validate.reference_table.satellite_without_v1`).

**Relationships**

- `satellite` is attached to exactly one parent (hub or link).
- `satellite` **has many** `satellite_column`.
- `satellite` is referenced by:
  - `reference_table_satellite_assignment.reference_satellite_id`.
  - `pit.satellite_ids` (list of satellites included in a PIT).

---

### 7.2 `satellite_column`

Maps source columns into a satellite, with extra semantics.

| Field                        | Type       | Required | Description                                                                                                                 |
| ---------------------------- | ---------- | -------- | --------------------------------------------------------------------------------------------------------------------------- |
| satellite_column_id          | identifier | PK       | Unique identifier of the satellite column.                                                                                  |
| satellite_id                 | identifier | ✓ (FK)  | FK to `satellite.satellite_id`.                                                                                           |
| source_column_id             | identifier | ✓ (FK)  | FK to `source_column.source_column_id`.                                                                                   |
| column_sort_order            | int        | ✓       | 1-based position of this column within the satellite. Unique per satellite. Auto-assigned on creation (next available integer). Controls the order of columns in generated hashdiff lists (stage `.sql`) and payload lists (satellite `.sql`/`.yml`). |
| is_multi_active_key          | boolean    | ✓       | Indicates if this column is part of the multi-active key (default:`false`).                                               |
| include_in_delta_detection   | boolean    | ✓       | If `true`, column is included in hashdiff/delta detection; if `false`, it is excluded (default: `true`).              |
| hashdiff_sort_order          | int        |         | Optional 1-based position of this column in the hash diff, where it differs from `column_sort_order`. Columns without one follow in `column_sort_order`. datavault4dbt doesn't sort a hash diff's columns, so their order is part of its value. |
| target_column_name           | string     |          | Optional target column name for renaming; default is the physical source column name.                                       |
| target_column_transformation | string     |          | Optional transformation expression used to derive this column (e.g. placeholders, functions, or COALESCE-like expressions). |
| target_column_datatype | string |  | Data type of the transformed value, needed by datavault4dbt for an expression. Defaults to the source column's data type. |
| payload_quoting | string |  | Standard satellites: the quotes the payload writes around the column's name, for a name that is a reserved word on the warehouse: `brackets` (`[from]`, SQL Server and other T-SQL warehouses), `double_quotes`, `backticks`; empty: none (default). datavault4dbt's `sat_v0` writes its payload as given on every warehouse but Snowflake; its other macros quote names themselves. Importing a dbt project fills it from the satellite's `src_payload` (spec D49). |
| description                  | string     |          | Optional description; inherits the source column's when empty. |
| created_at                   | datetime   | ✓       | Timestamp when the record was created.                                                                                      |
| updated_at                   | datetime   | ✓       | Timestamp when the record was last updated.                                                                                 |

> **`column_sort_order` import behaviour:** When importing via SQLite or Excel (sheets `standard_satellite`, `ref_sat`, `non_historized_satellite`, `multiactive_satellite`), the value is read from the column **`Target_Column_Sort_Order`** and stored directly. If the column is absent or blank in the source file the sort order is auto-assigned as the next integer within the satellite.

**Relationships**

- `satellite_column` belongs to one `satellite` and one `source_column`.
- `satellite_column` is referenced by `reference_table_satellite_assignment.include_columns` / `exclude_columns`.

---

## 8. Snapshot & Reference Modeling

These tables define snapshot behavior and reference modeling options.

### 8.1 `snapshot_control_table`

Stores global snapshot configuration.

| Field                     | Type       | Required | Description                                                                                            |
| ------------------------- | ---------- | -------- | ------------------------------------------------------------------------------------------------------ |
| snapshot_control_table_id | identifier | PK       | Unique identifier of the snapshot control table.                                                       |
| project_id                | identifier | ✓ (FK)  | FK to `Project`.                                                                                     |
| snapshot_start_date       | date       | ✓       | Start date of snapshot range (default: beginning of (year of today - 5 years); format `YYYY-MM-DD`). |
| snapshot_end_date         | date       |          | Last date of the snapshot range (datavault4dbt `end_date`; format `YYYY-MM-DD`). Empty (the default): the range runs up to the current date. |
| daily_snapshot_time       | time       | ✓       | Daily snapshot time (default:`08:00:00`; format `hh:mm:ss`).                                       |
| sdts_alias                | string     |          | Name of the snapshot date column. Empty: datavault4dbt's `sdts_alias` variable. |
| v0_maintained_in_dbt      | boolean    | ✓       | The control's v0 model (the snapshot dates) is maintained in the dbt project, e.g. a calendar of its own (default: `false`). TurboVault generates only the logic model (v1), which reads it with `ref()`; start date, end date and daily time are then unused. The v0 model's name is the control's `snapshot_control_v0` output. |
| created_at                | datetime   | ✓       | Timestamp when the record was created.                                                                 |
| updated_at                | datetime   | ✓       | Timestamp when the record was last updated.                                                            |

---

### 8.2 `snapshot_control_logic`

Defines reusable snapshot logic patterns.

| Field                              | Type       | Required | Description                                                                                                                                                                               |
| ---------------------------------- | ---------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| snapshot_control_logic_id          | identifier | PK       | Unique identifier of the snapshot logic entry.                                                                                                                                            |
| snapshot_control_table_id          | identifier | ✓ (FK)  | FK to `snapshot_control_table.snapshot_control_table_id`.                                                                                                                               |
| snapshot_control_logic_column_name | string     | ✓       | Name of the logic column the snapshot control's logic model computes; PITs and reference tables select snapshots by it (`snapshot_trigger_column`). Rules with the same column name make one column. |
| snapshot_component                 | string     | ✓       | One of:`daily`, `beginning_of_week`, `end_of_week`, `beginning_of_month`, `end_of_month`, `beginning_of_quarter`, `end_of_quarter`, `beginning_of_year`, `end_of_year`. Generated as datavault4dbt's `log_logic` intervals: `daily`, `beginning_of_week` (`weekly`), `beginning_of_month` (`monthly`), `beginning_of_year` (`yearly`), one each per column. The other components have no datavault4dbt interval: generation leaves them out with a `SNAP_002` warning. |
| snapshot_duration                  | int        |          | Duration value for the snapshot window (e.g. 3, 6, 12).                                                                                                                                   |
| snapshot_unit                      | string     |          | Unit for duration:`DAY`, `WEEK`, `MONTH`, `QUARTER`, `YEAR`.                                                                                                                    |
| snapshot_forever                   | boolean    | ✓       | If `true`, `snapshot_duration` and `snapshot_unit` must be `NULL` and snapshot is open-ended.                                                                                     |
| created_at                         | datetime   | ✓       | Timestamp when the record was created.                                                                                                                                                    |
| updated_at                         | datetime   | ✓       | Timestamp when the record was last updated.                                                                                                                                               |

A control whose rules form one column named like the `datavault4dbt.snapshot_trigger_column` variable
(default `is_active`) is generated as a `log_logic` mapping, which every datavault4dbt version reads.
Several columns are generated as a list of `{column: {...}}` entries, which newer datavault4dbt versions
read (1.18 does, 1.0 doesn't). A new project's default snapshot control has one `is_active` column: daily
snapshots for 3 months, weekly for a year, monthly for 5 years, yearly forever.

**Relationships**

- `snapshot_control_logic` **belongs to** `snapshot_control_table`.
- Referenced by:
  - `reference_table.snapshot_control_logic_id`
  - `pit.snapshot_control_logic_id`

---

### 8.3 `reference_table`

Represents a reference table based on a reference hub.

| Field                         | Type       | Required | Description                                                                                                        |
| ----------------------------- | ---------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
| reference_table_id            | identifier | PK       | Unique identifier for the reference table.                                                                         |
| project_id                    | identifier | ✓ (FK)  | FK to `Project`.                                                                                                 |
| reference_table_physical_name | string     | ✓       | Physical name of the reference table.                                                                              |
| reference_hub_id              | identifier | ✓ (FK)  | FK to `hub.hub_id`; must refer to a hub with `hub_type = reference`.                                           |
| historization_type            | string     | ✓       | Historization strategy:`latest`, `full`, or `snapshot_based` (generated as `historized: 'snapshot'` with the snapshot control's logic model as `snapshot_relation` and its logic column as `snapshot_trigger_column`). |
| snapshot_table_id             | identifier |          | FK to `snapshot_control_table.snapshot_control_table_id` when `historization_type` requires snapshot handling. |
| snapshot_control_logic_id     | identifier |          | FK to `snapshot_control_logic.snapshot_control_logic_id` when snapshot-based logic is used.                      |
| description                   | string     |          | Optional description, written to the reference table's model YAML. |
| created_at                    | datetime   | ✓       | Timestamp when the record was created.                                                                             |
| updated_at                    | datetime   | ✓       | Timestamp when the record was last updated.                                                                        |

**Relationships**

- `reference_table` references:
  - one `reference` hub,
  - optionally a `snapshot_control_table`,
  - optionally a `snapshot_control_logic`.
- `reference_table` **has many** `reference_table_satellite_assignment`.

---

### 8.4 `reference_table_satellite_assignment`

Assigns reference satellites to a reference table and controls column inclusion/exclusion.

| Field                                   | Type       | Required | Description                                                                        |
| --------------------------------------- | ---------- | -------- | ---------------------------------------------------------------------------------- |
| reference_table_satellite_assignment_id | identifier | PK       | Unique identifier for the satellite assignment.                                    |
| reference_table_id                      | identifier | ✓ (FK)  | FK to `reference_table.reference_table_id`.                                      |
| reference_satellite_id                  | identifier | ✓ (FK)  | FK to `satellite.satellite_id`; must refer to a satellite of type `reference`. |
| include_columns                         | list[id]   |          | Optional list of `satellite_column.satellite_column_id` to explicitly include.   |
| exclude_columns                         | list[id]   |          | Optional list of `satellite_column.satellite_column_id` to explicitly exclude.   |
| include_other                           | list[string] |        | Columns of the satellite's v1 view that aren't satellite columns (its hash diff, load end date, is-current flag), included by name. |
| exclude_other                           | list[string] |        | The same, excluded by name.                                                        |
| created_at                              | datetime   | ✓       | Timestamp when the record was created.                                             |
| updated_at                              | datetime   | ✓       | Timestamp when the record was last updated.                                        |

> **Rule of thumb:** If `include_columns` is non-empty, only those columns are included.
> If `include_columns` is empty and `exclude_columns` is set, all except the excluded ones are included.
> `include_other` / `exclude_other` add their names to the include or exclude list.

**Relationships**

- `reference_table_satellite_assignment` **belongs to**:
  - one `reference_table`,
  - one `satellite` (of type `reference`).
- Uses many `satellite_column` entries via `include_columns` / `exclude_columns`.

---

## 9. PIT (Point-in-Time) Structures

### 9.1 `pit`

Defines Point-in-Time structures over satellites for a tracked hub or link.

| Field                                      | Type       | Required | Description                                                                                        |
| ------------------------------------------ | ---------- | -------- | -------------------------------------------------------------------------------------------------- |
| pit_id                                     | identifier | PK       | Unique identifier of the PIT definition.                                                           |
| project_id                                 | identifier | ✓ (FK)  | FK to `Project`.                                                                                 |
| pit_physical_name                          | string     | ✓       | Physical name of the PIT structure.                                                                |
| tracked_entity_id                          | identifier | ✓       | Identifier of the tracked entity (hub or link).                                                    |
| snapshot_table_id                          | identifier |          | FK to `snapshot_control_table.snapshot_control_table_id`.                                        |
| snapshot_control_logic_id                  | identifier |          | FK to `snapshot_control_logic.snapshot_control_logic_id`.                                        |
| dimension_key_column_name                  | string     |          | Optional name of the dimension key column generated in the PIT.                                    |
| pit_type                                   | string     |          | Optional PIT type (implementation-specific classification).                                        |
| custom_record_source                       | string     |          | Optional custom record source value for the PIT, written as `custom_rsrc`.                       |
| use_snapshot_optimization                  | boolean    |          | datavault4dbt `snapshot_optimization`, written only when set. Empty (the default): datavault4dbt's default (off). |
| include_business_objects_before_appearance | boolean    | ✓       | If `true`, includes business keys before their first appearance in the PIT (default: `false`). |
| reads_satellite_v1                         | boolean    | ✓       | If `true`, the PIT lists its satellites' v1 views (load end dates) instead of their v0 models; a satellite without a v1 view is listed by its v0 model (default: `false`). |
| satellite_ids                              | list[id]   | ✓       | List of `satellite.satellite_id` entries included in the PIT structure.                          |
| created_at                                 | datetime   | ✓       | Timestamp when the record was created.                                                             |
| updated_at                                 | datetime   | ✓       | Timestamp when the record was last updated.                                                        |

> As with `satellite.parent_entity_id`, `tracked_entity_id` will be implemented with additional type information or separate FKs to `hub` / `link`.

**Relationships**

- `pit` references:
  - a tracked hub or link,
  - optional `snapshot_control_table`,
  - optional `snapshot_control_logic`,
  - many `satellite` entries via `satellite_ids`.

---

## 10. Model Outputs

### 10.1 `model_output`

How one dbt model of an entity is generated. Every entity becomes one or more
dbt models; a `model_output` stores what differs from TurboVault's defaults for
one of them: its name, the folder its files go to, and the settings of its
`config()` block. An imported dbt project keeps its models' names, folders and
settings this way. Without a row, or with empty fields, a model is generated as
TurboVault derives it.

| Entity           | Kinds of model (`kind`)                                     | Derived name |
| ---------------- | ----------------------------------------------------------- | ------------ |
| source table     | `stage`, `prestage` (the dbt project's model the stage reads) | `stage_naming` / `prestage_naming` patterns |
| hub              | `hub`, `effectivity_satellite`, `record_tracking_satellite` | the physical name; the satellite naming patterns |
| link             | `link`, `effectivity_satellite`, `record_tracking_satellite` | the physical name; the satellite naming patterns |
| satellite        | `satellite_v0`, `satellite_v1`                              | `satellite_v0_naming` / `satellite_v1_naming` |
| PIT              | `pit`                                                       | the physical name |
| reference table  | `reference_table`                                           | the physical name |
| snapshot control | `snapshot_control_v0`, `snapshot_control_v1`                | `<name>_v0` / `<name>_v1` |

| Field             | Type       | Required | Description |
| ----------------- | ---------- | -------- | ----------- |
| model_output_id   | identifier | PK       | Unique identifier. |
| project_id        | identifier | ✓ (FK)   | Set from the entity. |
| kind              | string     | ✓        | Which of the entity's models (table above). |
| framework         | string     | ✓        | The output the model belongs to: `dbt` (default). Another output, e.g. SQLMesh, gets rows of its own. A model is unique per entity, framework and kind. |
| source_table_id, hub_id, link_id, satellite_id, pit_id, reference_table_id, snapshot_control_id | identifier | exactly one | The entity. |
| model_name        | string     |          | The model's name, and its file's. Not for hubs, links, PITs and reference tables: their physical name is their model name. No spaces, dots or slashes; unique in the project. |
| folder            | string     |          | Folder of the model's files, relative to the dbt project (e.g. `models/raw_vault/hubs`). Must stay inside the project. Empty: TurboVault's layer folder. |
| alias             | string     |          | `config(alias=...)`. |
| schema_name       | string     |          | `config(schema=...)`. |
| database_name     | string     |          | `config(database=...)`. |
| materialized      | string     |          | `config(materialized=...)`; empty: the layer's (or the model kind's own, e.g. views for satellite v1). |
| tags              | list       |          | The model's own tags, added to TurboVault's default tags (`['hub', 'raw_vault', <group>]`, ...). The project setting `add_default_tags` turns the default tags off. |
| config            | mapping    |          | Further `config()` keys, written as they are (`unique_key`, `post_hook`, `on_schema_change`, ...). Keys are identifiers, as a `config()` call takes them (`post_hook`, not `post-hook`); not the keys above. Values are any JSON values. |
| created_at, updated_at | datetime | ✓     | Timestamps. |

A pre-stage's model belongs to the dbt project: only its `model_name` is
stored. Every reference between models follows the resolved names: a stage in
its hubs, links and satellites, a v0 table in its v1 view, satellites and the
snapshot control in a PIT, v1 views in a reference table. A satellite's v1 view
without a folder of its own goes to its v0 table's folder, an effectivity or
record-tracking satellite to its parent's, a snapshot control's logic to its
table's. See the [generation pipeline](07_generation-pipeline.md#model-names-folders-and-settings)
for how generation writes them.

Generation writes every value through escaping literals, so names, schemas,
aliases and tags aren't restricted to identifiers: an imported model keeps
e.g. a schema given as a Jinja expression. The rules live in
`engine.models.output_attributes`, shared with the JSON format.

#### In the JSON export: `generation_config` (issue #442)

The JSON export carries an entity's model outputs as its `generation_config`,
keyed by framework and then by kind. Only `dbt` is defined; another framework
gets its own key next to it.

```json
{
  "dbt": {
    "satellite_v0": {"file_path": "raw_vault/satellites/customer_details.sql"},
    "satellite_v1": {
      "model_name": "customer_details_current",
      "alias": "customer",
      "custom_config_json": {"persist_docs": {"relation": true}}
    }
  }
}
```

| JSON attribute       | Field          | Notes |
| -------------------- | -------------- | ----- |
| `model_name`         | `model_name`   | Only where it isn't the derived name. |
| `file_path`          | `folder`       | The model's `.sql` file relative to `models/`, with `/`; its file name is the model's name. On export, a folder outside `models/` (another dbt model path) can't be written this way: it's left out, with a warning. On import, the file name is stored as `model_name` only where it isn't the name TurboVault derives. |
| `alias`, `materialized`, `tags` | same | `tags` are the model's own, added to the default tags. |
| `schema`, `database` | `schema_name`, `database_name` | |
| `custom_config_json` | `config`       | |

A kind without stored values is left out; an export without
`generation_config` leaves the stored model outputs alone, one with an empty
one removes them. A `file_path` that leaves `models/` makes the export invalid.

The first implementation of #442 stored these attributes in a
`generation_config` JSON field on each entity (migration `0019`); migration
`0026` moved them onto `model_output` rows and dropped the fields.

---

This domain model specification is the reference for implementing the Django models in the TurboVault Engine.
Any structural changes (new tables, renamed fields, changed semantics) should be reflected here first and then applied consistently in the code.
