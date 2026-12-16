---
sidebar_position: 7
sidebar_label: Project Config
title: Project Config
---

# Configuration Schema Reference

This document is the **complete field-by-field reference** for the `config.yml` project configuration file. For a conceptual introduction and quick-start examples, see the [Configuration Overview](./01_overview.md).

## Overview

The `config.yml` file is the primary way to configure TurboVault Engine. It defines:
- Project metadata and settings
- Source metadata import options
- Database connection (optional)
- Data Vault configuration
- Output and export options

## File Structure

```yaml
project:           # Project identification (required)
source:            # Metadata import source (optional)
database:          # Database configuration (optional)
configuration:     # Data Vault settings (optional, has defaults)
output:            # Generation output settings (required)
```

---

## Configuration Sections

### `project` (Required)

Project metadata and identification.

**Fields:**

| Field | Type | Required | Description | Example |
|-------|------|----------|-------------|---------|
| `name` | string | Yes | Project name, used as dbt project name if not overridden | `"my_datavault"` |
| `description` | string | No | Project description | `"Sales Data Vault"` |

**Example:**

```yaml
project:
  name: "customer_datavault"
  description: "Customer 360 Data Vault Implementation"
```

**Validation:**
- `name` cannot be empty or only whitespace
- `name` is automatically trimmed

---

### `source` (Optional)

Configuration for importing source metadata from external sources.

**Currently Supported Types:**
- `excel` - Import from Excel spreadsheet
- `sqlite` - Import from SQLite database
- `json` - Import from a TurboVault JSON export (round-trip restore)

**Fields for Excel Source:**

| Field | Type | Required | Description | Example |
|-------|------|----------|-------------|---------|
| `type` | string | Yes | Must be `"excel"` | `"excel"` |
| `path` | string | Yes | Path to Excel file (relative or absolute) | `"./metadata/sources.xlsx"` |

**Fields for SQLite Source:**

| Field | Type | Required | Description | Example |
|-------|------|----------|-------------|---------|
| `type` | string | Yes | Must be `"sqlite"` | `"sqlite"` |
| `path` | string | Yes | Path to SQLite database file | `"./metadata/sources.sqlite"` |

**Fields for JSON Source:**

| Field | Type | Required | Description | Example |
|-------|------|----------|-------------|---------|
| `type` | string | Yes | Must be `"json"` | `"json"` |
| `path` | string | Yes | Path to a TurboVault JSON export file | `"./exports/model.json"` |

**Examples:**

```yaml
# Import from Excel
source:
  type: excel
  path: "./metadata/source_metadata.xlsx"
```

```yaml
# Import from a JSON export (round-trip restore)
source:
  type: json
  path: "./exports/model.json"
```

**Behavior:**
- If `source` is not provided, start with an empty project
- Source file doesn't need to exist at config load time (warning only)
- Relative paths are resolved from the config file location
- For the `json` type, the file must be a valid TurboVault JSON export produced by `turbovault generate --type json`; default snapshot controls are not created because the export already contains them

---

### `database` (Optional)

> **Important Note**: Database configuration should typically be defined at the workspace level in `turbovault.yml` (created via `turbovault workspace init`), not in the project's `config.yml`. This allows all projects in a workspace to share the same database connection. It is documented here for completeness.

Database connection configuration. If not specified, SQLite is used by default.

**Fields:**

| Field | Type | Required | Description | Example |
|-------|------|----------|-------------|---------|
| `engine` | string | Yes | Database backend engine | `"postgresql"` |
| `name` | string | Yes | Database name (or file path for SQLite) | `"turbovault_db"` |
| `user` | string | Conditional* | Database username | `"turbovault_user"` |
| `password` | string | Conditional* | Database password | `"secretpassword"` |
| `host` | string | Conditional* | Database host | `"localhost"` |
| `port` | integer | No | Database port (uses default if omitted) | `5432` |
| `options` | object | No | Additional database-specific options | See examples below |

\* Required for all engines except `sqlite3`

**Supported Engines:**

| Engine Value | Database | Default Port | Driver Package |
|-------------|----------|--------------|----------------|
| `sqlite3` | SQLite | N/A | Built-in |
| `postgresql` | PostgreSQL | 5432 | `psycopg2-binary` |
| `mysql` | MySQL/MariaDB | 3306 | `mysqlclient` |
| `mssql` | SQL Server | 1433 | `mssql-django` |
| `oracle` | Oracle | 1521 | `cx_Oracle` |
| `snowflake` | Snowflake | N/A | `django-snowflake` |

**Examples:**

**Default SQLite (no configuration needed):**
```yaml
# No database section = SQLite with default path
```

**Custom SQLite:**
```yaml
database:
  engine: sqlite3
  name: "./data/custom.db"
```

**PostgreSQL:**
```yaml
database:
  engine: postgresql
  name: turbovault_db
  user: turbovault_user
  password: your_password
  host: localhost
  port: 5432
  options:
    sslmode: require
    connect_timeout: 10
```

**MySQL:**
```yaml
database:
  engine: mysql
  name: turbovault_db
  user: turbovault_user
  password: your_password
  host: localhost
  port: 3306
  options:
    charset: utf8mb4
    init_command: "SET sql_mode='STRICT_TRANS_TABLES'"
```

**SQL Server:**
```yaml
database:
  engine: mssql
  name: turbovault_db
  user: turbovault_user
  password: your_password
  host: localhost
  port: 1433
  options:
    driver: "ODBC Driver 17 for SQL Server"
```

**Oracle:**
```yaml
database:
  engine: oracle
  name: xe
  user: turbovault_user
  password: your_password
  host: localhost
  port: 1521
```

**Snowflake:**
```yaml
database:
  engine: snowflake
  name: turbovault_db
  user: turbovault_user
  password: your_password
  host: your_account.snowflakecomputing.com
  options:
    account: your_account
    warehouse: COMPUTE_WH
    database: TURBOVAULT_DB
    schema: PUBLIC
```

**Validation:**
- For non-SQLite engines, `user`, `password`, and `host` are required
- Missing required database drivers will generate a warning with installation instructions

**See Also:** [Database Configuration Guide](/docs/03_configuration/02_database.md) for detailed setup instructions.

---

### `configuration` (Optional)

Project-level Data Vault configuration. If not provided, defaults are used.

**Fields:**

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `stage_schema` | string or null | No | `"stage"` | Schema name for staging layer; `null`: no custom schema (dbt models build into the target's schema) |
| `stage_database` | string | No | `null` | Database name for staging layer (optional) |
| `rdv_schema` | string or null | No | `"rdv"` | Schema name for Raw Data Vault layer; `null`: no custom schema |
| `rdv_database` | string | No | `null` | Database name for Raw Data Vault layer (optional) |
| `bdv_schema` | string or null | No | `"bdv"` | Schema name for Business Data Vault layer; `null`: no custom schema |
| `bdv_database` | string | No | `null` | Database name for Business Data Vault layer (optional) |
| `hashdiff_naming` | string | No | `"hd_[[ satellite_name ]]"` | Naming pattern for hashdiff columns |
| `hashkey_naming` | string | No | `"hk_[[ entity_name ]]"` | Naming pattern for hub/link hashkey columns |
| `satellite_v0_naming` | string | No | `"[[ satellite_name ]]_v0"` | Naming pattern for v0 satellite models |
| `satellite_v1_naming` | string | No | `"[[ satellite_name ]]_v1"` | Naming pattern for v1 satellite models |
| `record_tracking_satellite_naming` | string | No | `"[[ satellite_name ]]_ts"` | Naming pattern for record-tracking satellite models; `[[ satellite_name ]]` is the parent's name in lowercase, without its `_h`/`_l`/`_rh`/`_nl` suffix |
| `effectivity_satellite_naming` | string | No | `"[[ satellite_name ]]_es"` | Naming pattern for effectivity satellite models, like the record-tracking one |
| `stage_naming` | string | No | `"stg__[[ source_system ]]__[[ source_table ]]"` | Naming pattern for stage models: `[[ source_system ]]` is the source system's dbt name (lowercase, spaces as `_`), `[[ source_table ]]` the table's physical name in lowercase |
| `prestage_naming` | string | No | `"pstg__[[ source_system ]]__[[ source_table ]]"` | Naming pattern for the [pre-stage](../04_concepts/01_domain-model.md#35-pre-stages) models stages read, with the same placeholders |
| `default_record_source_value` | string | No | `null` | Record source of source systems and tables that set none: a column, SQL, or fixed text after a `!`. With none, a table uses its source system's name as fixed text |
| `default_static_part_of_record_source` | string | No | `null` | Static part of the record source (an SQL `LIKE` pattern) of tables that set none |
| `default_load_date_value` | string | No | `null` | Load date of source systems and tables that set none: a column or SQL. With none, `sysdate()` |
| `include_source_columns` | boolean | No | `true` | Whether stages pass all source columns on (datavault4dbt `include_source_columns`), for source systems and tables that set nothing |
| `enable_ghost_records` | boolean | No | `true` | Whether stages add ghost records, for source systems and tables that set nothing |
| `folders` | mapping | No | TurboVault's layout | Where generated models go: a folder pattern per layer or kind of model (see [Folder structure](#folder-structure)) |
| `use_model_folders` | boolean | No | `true` | Generate models in the folders stored for them (an imported dbt project's). `false`: in the folder patterns, each model keeping the settings its original folder gave it. `turbovault generate --standard-folders` does this for one run |
| `add_default_tags` | boolean | No | `true` | Give generated models TurboVault's default tags (`hub`, `raw_vault`, the group, ...). A model's own tags are added either way. A dbt project import suggests turning it off, so its models keep exactly their own tags |
| `use_delivery_method` | boolean | No | `false` | Use the delivery method of source tables: models loading only single-batch data use datavault4dbt's single-batch logic (`source_is_single_batch`) |
| `delivery_method` | string | No | `"multi_batch"` | Delivery method (`single_batch` / `multi_batch`) of source systems and tables that set none |

**Example:**

```yaml
configuration:
  stage_schema: "stg"
  stage_database: "dw_raw"
  rdv_schema: "raw_vault"
  bdv_schema: "business_vault"
  hashdiff_naming: "hd_[[ satellite_name ]]"
  hashkey_naming: "hk_[[ entity_name ]]"
  satellite_v0_naming: "[[ satellite_name ]]_v0"
  satellite_v1_naming: "[[ satellite_name ]]_v1"
  default_record_source_value: "![[ source_system ]].[[ source_table ]]"
  default_load_date_value: "sysdate()"
```

**Minimal Example (use defaults):**
```yaml
configuration:
  stage_schema: "stage"
  rdv_schema: "rdv"
  bdv_schema: "bdv"
```

**Validation:**
- Schema names must be valid SQL identifiers
- Only letters, numbers, underscores, and hyphens are allowed
- Schema names cannot be empty

---

### `output` (Optional)

dbt project generation and export configuration. All fields are optional — when omitted, TurboVault uses **convention-based output directories** inside the project folder.

**Fields:**

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `dbt_project_dir` | string | No | `exports/dbt_project/` | Override directory where the dbt project is generated |
| `sqlmesh_output_dir` | string | No | `exports/sqlmesh/` | Override directory where the SQLMesh project is generated |
| `json_output_dir` | string | No | `exports/json/` | Override directory for JSON exports |
| `dbml_output_dir` | string | No | `exports/dbml/` | Override directory for DBML exports |
| `iris_output_dir` | string | No | `exports/iris/` | Override directory for IRiS exports |
| `create_zip` | boolean | No | `false` | Whether to create a ZIP archive of the generated dbt or SQLMesh project |
| `export_sources` | boolean | No | `true` | Include source system definitions in export |
| `generate_tests` | boolean | No | `true` | Whether the generated models' YAML has dbt tests (`data_tests`) |
| `tests` | mapping | No | `{}` | Turns single generated tests off, e.g. `{hash_key_not_null: false}`; tests left out are on. Keys: `hash_key_unique`, `hash_key_not_null`, `business_key_unique`, `business_key_not_null`, `foreign_key_not_null`, `foreign_key_relationships`, `parent_key_not_null`, `parent_key_relationships`, `dimension_key_unique`, `dimension_key_not_null`, `snapshot_date_unique`, `snapshot_date_not_null` (see [dbt generation](../../backend/docs/06_dbt_generation.md#tests)) |
| `default_descriptions` | boolean | No | `true` | Whether the generated YAML describes a model or column without a stored description with a generic text ("Load date timestamp", "Hash key for ..."). Off: only stored descriptions are written |
| `keep_unchanged_files` | boolean | No | `false` | Generating into a dbt project, keep a model file that builds what TurboVault generates in another format: one call of the same datavault4dbt macro with the same parameters (`yaml_metadata` resolved, the macro's defaults applied), the same `config()` arguments, and no SQL of its own. The report counts the kept files (`write.files_kept_unchanged`). Importing a dbt project suggests it |

**Example:**

```yaml
output:
  create_zip: true
  export_sources: true
```

**Minimal Example (use all convention defaults):**
```yaml
# output section can be omitted entirely
```

**Override specific output paths:**
```yaml
output:
  dbt_project_dir: "/shared/dbt/customer_mdm"
  sqlmesh_output_dir: "/shared/sqlmesh/customer_mdm"
  json_output_dir: "./exports/json"
  dbml_output_dir: "./exports/dbml"
  iris_output_dir: "./exports/iris"
```

#### `output.sqlmesh` — SQLMesh Generator Settings (Optional)

Fine-grained settings for SQLMesh project generation. All fields are optional; defaults produce a working DuckDB-based project.

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `dialect` | string | No | `duckdb` | Target SQL dialect (`duckdb`, `postgres`, `snowflake`, `databricks`, `trino`, `bigquery`). Written into `config.json` for datavault4sqlmesh, and into `config.yaml` as `model_defaults.dialect` and the gateway's connection `type`. Set `null` to leave the dialect out and fill it in yourself (the project isn't runnable until then) |
| `gateway` | string | No | `local` | SQLMesh gateway name written into `config.yaml` |
| `start` | string | No | `2020-01-01` | Default model start date written into `config.yaml` (ISO 8601) |
| `requirement` | string | No | `null` | Database driver line written into `requirements.txt`, e.g. `sqlmesh[mssql]`. When unset it is derived from `dialect` (`sqlmesh[postgres]`, `sqlmesh[snowflake]`, …; none for DuckDB or dialects TurboVault doesn't list). Set `""` for no driver line. Only applies while `dialect` is unchanged |
| `ldts_alias` | string | No | `null` | Alias for the load date timestamp column |
| `rsrc_alias` | string | No | `null` | Alias for the record source column |
| `ledts_alias` | string | No | `null` | Alias for the load end date timestamp column |
| `hash` | string | No | `null` | Hash algorithm override (e.g. `MD5`, `SHA256`) |
| `end_of_all_times` | string | No | `null` | End-of-all-times sentinel value |
| `beginning_of_all_times` | string | No | `null` | Beginning-of-all-times sentinel value |
| `hashkey_input_case_sensitive` | boolean | No | `null` | Whether hashkey inputs are case-sensitive |
| `hashdiff_input_case_sensitive` | boolean | No | `null` | Whether hashdiff inputs are case-sensitive |
| `use_trim` | boolean | No | `null` | Whether to trim string columns before hashing |
| `quote_identifiers` | boolean | No | `null` | Whether to quote SQL identifiers (datavault4sqlmesh default: `true`). Usually leave unset; see the note below |
| `ghost_record_rsrc` | string | No | `null` | Record source value for ghost records |
| `ghost_record_error_rsrc` | string | No | `null` | Record source value for ghost error records |

Only non-null values are written into `config.json`. Fields set to `null` are omitted, and datavault4sqlmesh uses its own defaults.

**Existing projects:** these settings only reach `config.yaml`, `config.json` and `requirements.txt` when the files are first created. Re-generating never overwrites them, so your manual edits are kept. If you change a setting here later, generation warns about each kept file that no longer matches. For `config.json` it names the differing keys. Update the files by hand, or delete them and re-generate.

**Identifier case:** SQLMesh normalizes model and column names to the dialect's default case: lower case on PostgreSQL, DuckDB, Trino, Databricks and BigQuery, and upper case on Snowflake. So on PostgreSQL a hub named `rdv.CUSTOMER_H` becomes the table `rdv.customer_h`, with a column `hk_customer_h`. datavault4sqlmesh writes the generated names in the same case, so quoting can stay on. Source schema, table and column references in stage models keep their exact case, so mixed-case source tables still work. This requires a datavault4sqlmesh version that includes this normalization. With an older version, PostgreSQL stage models fail with `column "hk_..." does not exist`, and setting `quote_identifiers: false` works around it. That workaround also unquotes source references, which breaks mixed-case source tables.

**Minimal SQLMesh example (DuckDB, all defaults):**
```yaml
output:
  sqlmesh_output_dir: "./exports/sqlmesh"
  # output.sqlmesh block can be omitted entirely for DuckDB defaults
```

**PostgreSQL example:**
```yaml
output:
  sqlmesh:
    dialect: postgres
    gateway: prod
    start: "2023-01-01"
```

**Snowflake with custom hash and aliasing:**
```yaml
output:
  sqlmesh:
    dialect: snowflake
    hash: SHA256
    ldts_alias: load_dts
    rsrc_alias: rec_src
    hashkey_input_case_sensitive: false
    use_trim: true
```

**Path Resolution:**
- Paths are automatically resolved to absolute paths
- `~` (home directory) is expanded
- Relative paths are resolved from the project folder location

**Priority order** (highest → lowest):
1. CLI flag (`--output`, `--sqlmesh-output`, `--json-output`, `--dbml-output`, `--iris-output`)
2. Config value in `config.yml` (`output.dbt_project_dir`, `output.sqlmesh_output_dir`, etc.)
3. Convention default (`exports/<type>/` inside the project folder)

### Folder structure

`configuration.folders` sets where generated models go: a folder pattern, relative
to the dbt project, per layer and, optionally, per kind of model. Patterns not set
keep TurboVault's layout:

```yaml
configuration:
  folders:
    control: models/00_control
    sources: models/10_sources
    prestaging: models/15_prestaging
    staging: models/20_staging/[[ source_system ]]
    raw_vault: models/30_raw_vault/[[ group ]]
    business_vault: models/40_business_vault
    pit: models/40_business_vault/pits/[[ group ]]
```

| Key | Models | Default |
|-----|--------|---------|
| `control`, `sources`, `prestaging`, `staging`, `raw_vault`, `business_vault` | the layers | as above |
| `stage` | stages | `staging` |
| `hub`, `link`, `satellite`, `reference_table` | Raw Vault entities | `raw_vault` |
| `satellite_v1` | v1 views | next to their v0 satellite |
| `effectivity_satellite`, `record_tracking_satellite` | | next to their hub or link |
| `pit` | PITs | as above |
| `snapshot_control` | snapshot controls (both models) | `control` |

Placeholders:

| Placeholder | Value |
|-------------|-------|
| `[[ group ]]` | the entity's group as a technical name: lowercase, other characters as one `_` (`Sales & Ops` → `sales_ops`) |
| `[[ group_name ]]` | the group as it is named, with `/` and `\` as `_` (a name starting with `.` is an error, `NAM_009`) |
| `[[ source_system ]]` | the model's source system as a technical name (`SAP-ERP` → `sap_erp`) |
| `[[ source_system_name ]]` | the source system as it is named, with `/` and `\` as `_` (a name starting with `.` is an error, `NAM_009`) |

A model's source system:

- stage: its table's system
- hub: the system of its primary source tables
- link: the system of its source tables
- satellite and its v1 view: its table's system
- effectivity and record-tracking satellites: their hub's or link's system
- PIT: its hub's or link's system
- reference table: its reference hub's system

When the tables belong to several systems, the most common one counts; on a tie,
the first by name. The default patterns use it for stages only.

A folder whose placeholder has no value is left out: an entity without a group
sits in its layer's folder. Leave `[[ group ]]` out for no group folders. A
pattern must stay inside the dbt project and name a model path and a folder
(`models/rdv`); a pattern whose first folder isn't `models` adds it to
`model-paths`.

`dbt_project.yml` configures each layer's schema and materialization on the
fixed part of its pattern (`models/30_raw_vault` for `models/30_raw_vault/[[ group ]]`).
A model outside its layer's folder, or in a folder two layers share, carries
its layer's settings in its own `config()` block.

Example: hubs, links and satellites in subfolders of a subject area, stages per
source system, no group folders for PITs:

```yaml
configuration:
  folders:
    staging: models/staging/[[ source_system ]]
    raw_vault: models/raw_vault/[[ group_name ]]
    hub: models/raw_vault/[[ group_name ]]/hubs
    link: models/raw_vault/[[ group_name ]]/links
    satellite: models/raw_vault/[[ group_name ]]/satellites
    business_vault: models/business_vault
    pit: models/business_vault/pits
```

Models stored in a folder of their own (an imported dbt project's) stay there
while `use_model_folders` is on.

### `dbt_project` (Optional)

The dbt project this TurboVault project belongs to. `turbovault import` reads
its artifacts when no `--source` is given (see the
[CLI reference](../02_getting-started/01_cli-reference.md#turbovault-import)).
`turbovault generate --type dbt` writes into it when no `--output` is given. It
keeps the project's own `dbt_project.yml` and `packages.yml` (see
[Generate into an Existing dbt Project](../02_getting-started/01_cli-reference.md#generate-into-an-existing-dbt-project)).

It also keeps the `dbt_project.yml` settings of an imported dbt project, which
generation writes back into the generated `dbt_project.yml`.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `path` | path | No | The dbt project folder, absolute or relative to the directory the CLI runs in. The import finds `target/manifest.json` (or `manifest.json`), `target/catalog.json`, `dbt_project.yml` and the package files in it |
| `vars` | mapping | No | The dbt project's variables (datavault4dbt's and others), written to the `vars:` block |
| `models` | mapping | No | The project's `models:` block (folder-level `+materialized`, `+schema`, `+tags`, hooks, ...) without the project-name level. Generation merges it with TurboVault's layer folders, whose settings win for those folders |
| `settings` | mapping | No | Other `dbt_project.yml` settings, written as they are: `version`, paths, `clean-targets`, `seeds:`, `snapshots:`, `on-run-start`, `dispatch`, other packages' `models:` entries, ... TurboVault's model paths are added to the imported `model-paths` |
| `packages` | list | No | The dbt project's packages, as `packages.yml` lists them. Generation writes them into `packages.yml`, adding datavault4dbt when none of them is |
| `datavault4dbt_dispatch` | list | No | The packages dbt searches for datavault4dbt's macros before datavault4dbt: the project and packages with their own versions of them (`default__hub`, ...). Set, the generated `dbt_project.yml` gets `dispatch: [{macro_namespace: datavault4dbt, search_order: [..., datavault4dbt]}]`, replacing a dispatch for datavault4dbt in `settings`. Empty (default): none is written, and dbt searches the project before datavault4dbt anyway |

The project's name and profile go to `output.dbt_project_name` and
`configuration.profile_name`.

**Example:**

```yaml
dbt_project:
  path: ../analytics_dbt
  vars:
    datavault4dbt.hash: SHA2
  models:
    raw_vault:
      +schema: rdv
      +materialized: incremental
  settings:
    seeds:
      analytics:
        +schema: seeds
  packages:
    - package: ScalefreeCOM/datavault4dbt
      version: [">=1.9.0", "<2.0.0"]
    - package: dbt-labs/dbt_utils
      version: 1.3.0
  datavault4dbt_dispatch: [analytics, company_macros]
```

---

## Complete Configuration Example

### Minimal Configuration

```yaml
project:
  name: "minimal_project"

output:
  dbt_project_dir: "./dbt_output"
```

### Full Configuration with PostgreSQL

```yaml
project:
  name: "enterprise_datavault"
  description: "Enterprise Customer 360 Data Vault"

source:
  type: excel
  path: "./metadata/source_definitions.xlsx"

database:
  engine: postgresql
  name: turbovault_production
  user: dv_admin
  password: ${DB_PASSWORD}  # Use environment variable (requires external tool)
  host: db.example.com
  port: 5432
  options:
    sslmode: require
    connect_timeout: 10

configuration:
  stage_schema: "stg"
  stage_database: "dw_staging"
  rdv_schema: "rdv"
  rdv_database: "dw_core"
  bdv_schema: "bdv"
  bdv_database: "dw_core"
  hashdiff_naming: "hd_[[ satellite_name ]]"
  hashkey_naming: "hk_[[ entity_name ]]"

output:
  dbt_project_dir: "/shared/dbt/enterprise_dv"
  create_zip: true
  export_sources: true
```

---

## Validation

TurboVault validates your configuration when loading:

### Schema Validation (Pydantic)
- **Type checking** - Ensures fields have correct types
- **Required fields** - Verifies all required fields are present
- **Value constraints** - Checks valid values (e.g., valid engine types)
- **Cross-field validation** - Validates dependencies between fields

### Additional Validation
- **File existence** - Warns if source files don't exist
- **Path resolution** - Resolves and validates paths
- **Database drivers** - Warns if required drivers aren't installed
- **SQL identifiers** - Validates schema names

### Validation Errors

If validation fails, you'll see detailed error messages:

```
Configuration validation failed in config.yml:
  - project.name: Field required
  - output.dbt_project_dir: Field required
  - database.user: Database engine 'postgresql' requires the following fields: user, password, host
```

---

## Environment-Specific Configuration

Manage multiple environments with separate config files:

```bash
# Development
config.dev.yml

# Staging
config.staging.yml

# Production
config.prod.yml
```

**Usage:**
```bash
# Copy the desired environment config to the active config location
cp config.dev.yml config.yml

# Alternatively use project folders for environments
turbovault generate --project my_project_dev
```

---

## Best Practices

### 1. Version Control

**Do commit:**
- `config.example.yml` - Template with placeholders
- Environment-specific configs with defaults

**Don't commit:**
- Passwords or secrets
- Production database credentials
- Personal development configs

**Use `.gitignore`:**
```gitignore
config.local.yml
config.prod.yml
.env
```

### 2. Security

- **Never commit passwords** - Use environment variables or secret managers
- **Use separate database users** - Don't use admin/root accounts
- **Restrict permissions** - Grant only necessary privileges
- **Enable SSL/TLS** - For production databases

### 3. Organization

- **Descriptive project names** - Use meaningful, readable names
- **Consistent naming** - Follow a naming convention for schemas/databases
- **Document decisions** - Use the `description` field
- **Separate concerns** - Different configs for different environments

### 4. Performance

- **Use PostgreSQL for production** - Better concurrency and performance
- **Enable connection pooling** - For high-traffic scenarios
- **Optimize database location** - Colocate database with application when possible

---

## Troubleshooting

### Config File Not Found

**Error:**
```
Config file not found: config.yml
Please create a config.yml file. See config.example.yml for reference.
```

**Solution:** Create a `config.yml` file based on the example.

### Invalid YAML Syntax

**Error:**
```
Failed to parse YAML in config.yml:
mapping values are not allowed here
```

**Solution:** Check YAML syntax (indentation, colons, quotes).

### Unknown Fields

**Error:**
```
Configuration validation failed:
  - Extra inputs are not permitted
```

**Solution:** Remove unknown fields or check spelling.

### Database Connection Issues

See the [Database Configuration Guide](/docs/03_configuration/02_database.md) for detailed troubleshooting.

---

## Further Reading

- [Database Configuration Guide](/docs/03_configuration/02_database.md)
