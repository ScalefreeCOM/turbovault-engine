# dbt Project Generation

TurboVault Engine can generate complete, ready-to-use dbt projects from your Data Vault model using the `turbovault generate` command.

## Quick Start

```bash
# Generate dbt project from your Data Vault model
turbovault generate --project "My Project"

# Generate to a specific directory
turbovault generate --project "My Project" --output ./my_dbt_project

# Generate with ZIP archive
turbovault generate --project "My Project" --zip
```

## CLI Options

| Option | Short | Description | Default |
|--------|-------|-------------|---------|
| `--project` | `-p` | Project name (required or interactive) | Interactive |
| `--output` | `-o` | Output directory path | `./output/{project_name}` |
| `--mode` | `-m` | Validation mode: `strict` or `lenient` | `strict` |
| `--zip` | `-z` | Create ZIP archive after generation | `false` |
| `--skip-validation` | | Skip pre-generation validation | `false` |
| `--no-v1-satellites` | | Skip generating satellite _v1 views | `false` |
| `--model-folders` / `--standard-folders` | | Models in their stored folders, or in the project's folder patterns (names and settings stay) | the project's `use_model_folders` |

Models with stored model outputs (e.g. imported from an existing dbt project)
keep their own name, folder and `config()` settings instead of the structure
below; see "Model Outputs" in `docs/04_concepts/01_domain-model.md`.

## Generated Project Structure

```
output/my_project/
├── dbt_project.yml         # dbt project configuration
├── packages.yml            # dbt packages (datavault4dbt)
├── models/
│   ├── staging/
│   │   ├── sources.yml     # All source definitions
│   │   ├── {source_system}/
│   │   │   ├── stg__*.sql      # Stage models
│   │   │   └── stg__*.yml      # Stage schemas
│   ├── raw_vault/
│   │   ├── {group}/            # Grouped by domain
│   │   │   ├── hub_*.sql/yml   # Hub models
│   │   │   ├── link_*.sql/yml  # Link models
│   │   │   ├── sat_*_v0.sql/yml  # Satellite v0 models
│   │   │   └── sat_*_v1.sql/yml  # Satellite v1 views
│   ├── business_vault/
│   │   ├── pits/
│   │   │   └── pit_*.sql/yml   # Point-in-Time models
│   │   └── reference_tables/
│   │       └── ref_*.sql/yml   # Reference table models
│   └── control/
│       ├── control_snap_v0.sql/yml  # Snapshot control table
│       └── control_snap_v1.sql/yml  # Snapshot control logic
├── macros/
├── tests/
├── seeds/
├── analyses/
└── snapshots/
```

## Validation

Pre-generation validation catches common errors before generating files:

### Errors (block generation in strict mode)
| Entity | Rule | Code |
|--------|------|------|
| Hub (standard) | Must have hashkey | HUB_001 |
| Hub | Must have ≥1 business key | HUB_002 |
| Link | Must have hashkey | LNK_001 |
| Link | Must reference ≥2 hubs | LNK_002 |
| Satellite | Must have parent entity | SAT_001 |
| Satellite | Must have stage assigned | SAT_002 |
| Stage | Must have source_table | STG_001 |
| Source | Must have schema_name | SRC_001 |
| Source | `sources_file` is a `.yml` file inside the dbt project | SRC_003 |

### Warnings (logged but don't block)
| Entity | Rule | Code |
|--------|------|------|
| Hub | No source tables defined | HUB_003 |
| Satellite | No payload columns | SAT_003 |
| Satellite (standard) | Payload column named like an SQL reserved word, without payload quoting | SAT_005 |
| Model | SQL generated but YAML missing | YML_001 |

### Validation Modes

- **Strict mode** (default): Stop on first error
- **Lenient mode**: Skip invalid entities, continue with valid ones

```bash
# Use lenient mode to generate what's valid
turbovault generate --project "My Project" --mode lenient
```

## Satellite v0 and v1 Models

The generator creates two models for each satellite:

1. **v0 model** (`sat_*_v0.sql`): Core incremental satellite using `datavault4dbt.sat_v0()`
2. **v1 model** (`sat_*_v1.sql`): View with load_end_date using `datavault4dbt.sat_v1()`

The `_v0` / `_v1` suffixes are the defaults of the `satellite_v0_naming` and
`satellite_v1_naming` patterns. With other patterns, file names and every
reference (`sat_v0` of the v1 view, `sat_names` of PITs, `ref_satellites` of
reference tables) follow them.

A PIT lists the satellites' v0 models, or their v1 views when the PIT's
`reads_satellite_v1` is set (a satellite without a v1 view keeps its v0
model).

To skip v1 generation:

```bash
turbovault generate --project "My Project" --no-v1-satellites
```

`sat_v0` writes its payload as given on every warehouse but Snowflake. A
payload column named like a reserved word (`from`, `to`) needs quotes there:
set the satellite column's payload quoting (`brackets` on SQL Server and
other T-SQL warehouses, `double_quotes` on most others, `backticks`), and the v0 model lists
it as `- "[from]"`. The other models name it as it is; datavault4dbt quotes
names itself there.

## Snapshot controls maintained in the dbt project

A snapshot control whose `v0_maintained_in_dbt` is set gets no v0 model: its
dates come from a model of the dbt project (a calendar of its own), which the
generated logic model (`control_snap_v1`) reads with `ref()`. Generation warns
(`render.snapshot_control.v0_maintained_in_dbt`) unless the dbt project
generated into has a model of that name; generate into that dbt project.

## Generating into an existing dbt project

With `output.keep_unchanged_files: true`, a model file the folder already has
stays as it is where it builds what TurboVault generates: one call of the same
datavault4dbt macro with the same parameters and the same `config()`, and no
SQL of its own. A first generation into an imported dbt project then rewrites
only the files whose models change. The report counts the kept files
(`write.files_kept_unchanged`).

The dbt project's own `dbt_project.yml` stays, and its folder settings apply to
the models in the folders it configures. Where they build a model otherwise
than its layer's materialization setting says (another value, or none, which
makes dbt build a view) and the model's `config()` sets none of its own,
generation warns `render.project_materialization_differs`, once per layer and
value, naming the folders and models (spec D57). Set `+materialized` on the
folders, or change the layer setting.

## Tests

With `output.generate_tests` on (the default), each model's YAML file tests it:

- `unique` and `not_null` on a Hub's and a Link's hash key (and the keys of
  PITs and snapshot controls); `not_null` on a Link's foreign hash keys and a
  Satellite's parent hash key (a reference Satellite's reference keys);
- `relationships` on a Link's foreign hash keys, to the Hub's hash key; on a
  Satellite's parent hash key, to its Hub or Link; on a reference Satellite's
  reference keys, to the reference Hub.

`output.test_arguments` places a test's arguments (`to`, `field`):

| Value | Written | dbt |
|-------|---------|-----|
| `top_level` (default) | `relationships: {to: ..., field: ...}` | every version; 1.10+ warns that it is deprecated |
| `nested` | `relationships: {arguments: {to: ..., field: ...}}` | 1.12+; 1.10 and 1.11 with the flag `require_generic_test_arguments_property` |

Importing a dbt project suggests the value its dbt version or flag expects.

`output.tests` turns each of these tests off on its own (spec D56), e.g.
`tests: {hash_key_not_null: false}`. Tests left out are on;
`output.generate_tests: false` still turns all off.

| Key | Test |
|-----|------|
| `hash_key_unique`, `hash_key_not_null` | A Hub's and a Link's own hash key; `not_null` also a PIT's tracked hash key |
| `business_key_unique`, `business_key_not_null` | A Hub's business keys (`not_null`); a reference Hub's keys (`unique` only where the Hub has one key) |
| `foreign_key_not_null`, `foreign_key_relationships` | A Link's foreign hash keys; `relationships` to the Hub's hash key |
| `parent_key_not_null`, `parent_key_relationships` | A Satellite's parent hash key, a reference Satellite's reference keys; `relationships` to the parent |
| `dimension_key_unique`, `dimension_key_not_null` | A PIT's dimension key |
| `snapshot_date_unique`, `snapshot_date_not_null` | A snapshot control's snapshot date |

## Column names and descriptions in the YAML

The YAML files name the columns datavault4dbt adds (load date, record source,
load end date, snapshot date, is-current flag, ...) as the project's
datavault4dbt variables do: `datavault4dbt.ldts_alias`, `rsrc_alias`,
`ledts_alias`, `sdts_alias`, `is_current_col_alias`, `is_active_alias`,
`stg_alias` in the generated `dbt_project.yml`'s `vars:`, or in the one of the
dbt project generated into when TurboVault keeps it. Without them they use
datavault4dbt's defaults (`ldts`, `rsrc`, `ledts`, `sdts`, `IS_CURRENT`,
`is_active`, `stg`). An entity's own alias wins (a satellite v1's
`ledts_alias`, an effectivity satellite's `is_active_alias`, a snapshot
control's `sdts_alias`). A PIT lists `hk_<model>` and `<load date>_<model>`
for each satellite model it reads, as datavault4dbt's `pit` writes them
(spec D54).

A model or column without a stored description gets a generic one ("Load
date timestamp", "Hash key for customer_h"). `output.default_descriptions:
false` leaves these out: only stored descriptions are written, and the columns
are still listed with their tests (spec D55). The texts are the templates'.

## Custom Templates

Templates can be customized via Django Admin:

1. Start the admin server: `turbovault serve`
2. Navigate to **Model Templates**
3. Create custom templates for specific entity types

The generator checks database templates first, then falls back to file-based defaults.

Custom templates must write the `config()` block with `model_config(...)` and
take model names and references from the template variables (`stage_name`,
`v0_name`, `satellite_models`, ...) instead of building names themselves; see
"Model names, references and config (dbt)" in
`docs/02_getting-started/04_admin-guide.md`.

## Using the Generated Project

After generation:

```bash
cd output/my_project

# Install dbt packages
dbt deps

# Compile to check for errors
dbt compile

# Run models
dbt run
```

## Example Output

```
[1/5] Building export for project: pizza_delivery_empire
[2/5] Validating export data...
⚠ Found 1 warning(s):
  ⚠ [HUB_003] hub:hub_country - Hub has no source tables defined
[3/5] Configuring generator...
[4/5] Generating dbt project to: ./output/pizza_delivery_empire
[5/5] Generation complete!

╭─────────────── Generation Summary ───────────────╮
│ ✓ Success                                        │
│                                                  │
│ Output path: C:\...\output\pizza_delivery_empire │
│ Total files: 68                                  │
│                                                  │
│ Stages: 7                                        │
│ Hubs: 5                                          │
│ Links: 3                                         │
│ Satellites (v0): 8                               │
│ Satellite views (v1): 7                          │
│ PITs: 1                                          │
│ Reference tables: 1                              │
│ Snapshot controls: 1                             │
╰──────────────────────────────────────────────────╯

✓ dbt project generated at: C:\...\output\pizza_delivery_empire
```
