# Import Issue Codes

Every diagnostic produced by the import pipeline carries a stable
machine-readable `code`. The frontend uses these codes to localize and
deep-link errors; the CLI groups them in summary tables.

## Parse stage

| Code | Cause | Suggestion shown to user |
|------|-------|--------------------------|
| `source.unreadable` | The file cannot be opened (permissions, corruption). | Confirm the file exists and is not open in another program. |
| `source.unsupported_format` | The selected source type does not match the file format. | Re-select the correct source type or upload a matching file. |
| `source.empty` | The file contains no parsable content. | Confirm the file has the expected sheets/tables. |
| `source.invalid_json` | The JSON file is malformed or not a Turbovault export. | Re-export the project as JSON and re-upload. |

## dbt project import

| Code | Severity | Cause | Suggestion shown to user |
|------|----------|-------|--------------------------|
| `dbt.manifest_missing` | error (abort) | No `manifest.json` in the dbt project folder (`target/manifest.json` or `manifest.json`). | Run `dbt parse` (no warehouse connection needed) or pass the manifest's path. |
| `dbt.unsupported_manifest_version` | error (abort) | The manifest isn't schema v12 (dbt 1.8 or later, dbt Cloud, dbt Fusion). | Regenerate it with a current dbt version (`dbt parse`). |
| `dbt.artifact_too_large` | error (abort) | An artifact is larger than 512 MB. | — |
| `dbt.artifacts_located` | info | Which artifacts the import found (manifest, catalog, `dbt_project.yml`, package files). | — |
| `dbt.catalog_missing` | warning | No `catalog.json`: column data types come from the YAML properties only. | Run `dbt docs generate` (it queries the warehouse) and import again. |
| `dbt.project_file_missing` | warning | No `dbt_project.yml`: `var()` calls fall back to their defaults, its settings can't come back into the generated `dbt_project.yml`, and folder-level settings can't be told apart from a model's own (models store what differs from TurboVault's layer settings). | Pass the project's `dbt_project.yml`. |
| `dbt.packages_missing` | info | No package file: the datavault4dbt version is unknown, both argument formats are read. | — |
| `dbt.models_left_out` | info | The models of a folder the import leaves out, with their count per macro: a Business Vault folder (`business_vault`, `bv`, `bdv`, `40_business_vault`, ...) whose business Hubs, Links and Satellites TurboVault doesn't import (PITs, reference tables and snapshot controls there are imported), or a folder excluded with `DbtSource.exclude_folders` / `--exclude-folder`. | Nothing: they stay in the dbt project. To import a Business Vault's entities as Raw Vault ones, import with `import_business_vault` / `--import-business-vault`. |
| `dbt.resource_not_imported` | info | Resources the import doesn't read, with their count (seeds, tests, dbt snapshots, analyses, exposures, ...). Seeds and snapshots stages read are pre-stages and counted apart. | — |
| `dbt.nothing_to_import` | error (abort) | No datavault4dbt model maps to TurboVault: nothing is planned (a `replace_all` never deletes everything because of an empty project). | Check that the project uses datavault4dbt macros. |

Mapping the models. Each issue locates the model by its dbt node id
(`location.node_id`), its file and the macro parameter concerned; an entity
left out is planned as a skip, so `replace_all` keeps the project's copy.

| Code | Severity | Cause | Suggestion shown to user |
|------|----------|-------|--------------------------|
| `dbt.model_render_failed` | error (model skipped) | A model that calls a Data Vault package can't be rendered. | Check that the model's Jinja parses with dbt; macros of other packages and `var()` calls without a value are the usual causes. |
| `dbt.macro_unsupported` | error (model skipped) | A Data Vault macro the import doesn't map (`xts`, other packages' macros). | — (the model stays in the dbt project) |
| `dbt.value_invalid` | error / warning | A metadata block that isn't valid YAML, or a parameter of the wrong shape (e.g. `source_model` naming nothing). The model or the value is left out. | Fix the model's metadata. |
| `dbt.value_unresolved` | warning | A parameter depends on a value the import can't know: `var()` without a value, `env_var()`, an unknown function. | Pass `dbt_project.yml` for the `vars`. |
| `dbt.parameter_ignored` | info | A parameter the macro doesn't know (also YAML lines that are SQL comments); datavault4dbt ignores it too. | — |
| `dbt.parameter_given_twice` | info | A parameter given in `yaml_metadata` and separately: the `yaml_metadata` value applies, as in datavault4dbt. | — |
| `dbt.parameter_unsupported` | warning (error where the model is skipped; info for a column the link hash key hashes beyond the Hubs' keys without `foreign_hashkeys` listing it, which becomes a dependent child key the generated link selects) | Something TurboVault generates differently, imported leniently: several dbt sources on one schema, several `rsrc_static` patterns, a per-source `link_hk`, an effectivity or record-tracking satellite reading other stages than TurboVault uses. A stage reading a source another stage reads is skipped. | Read the warning: it names what the generated model does. |
| `dbt.reference_unresolved` | error (entity skipped) | An entity loads from a stage, or hangs on a hash key, that isn't imported or isn't in the manifest. For a Satellite's parent hash key, the message may suggest a Hub whose own hash key a stage computes from the same columns (spec D51). | Check the model's `source_model(s)` / `parent_hashkey`. |
| `dbt.link_hub_ambiguous` | error (link skipped) | A link's foreign hash key matches no imported Hub, or several. A relationships test on the link's column (`to: ref('customer_h')`) names the Hub; with one, nothing is guessed, and a tested model that isn't an imported Hub is named with the reason. Without one, an aliased key is matched by the Hubs a stage loads under it, the Hub it names, or the one Hub the link already references. Where a stage computes some Hub's own hash key from the same columns, the message suggests that Hub (spec D51). | Name the foreign hash key like the Hub's hash key, add a relationships test to the Hub on the link's column, or import the Hub. |
| `dbt.hash_inputs_differ` | warning | A stage hashes other columns than its entity: a Hub's hash key other columns than the business keys the Hub maps, a Link's hash key other keys than its Hubs' and dependent child keys or in an order the Hub references can't express, a hash diff columns the Satellite doesn't carry or leaves out (a hash diff hashing none of the payload: all columns detect changes). Also a Satellite on a stage its Hub can't load from (the stage hashes another number of columns into the hash key), or whose Link doesn't load from it. TurboVault computes every hash value from its entity, so the value changes. | Check the stage's `hashed_columns` against the entity; a difference is usually a slip in the dbt project. |
| `dbt.link_hub_order` | info | A Link's stage hashes its Hubs' keys in another order than the Link's foreign hash keys list them: the Link's Hub references take the stage's order, so the hash key keeps its value. | — |
| `dbt.hub_source_added` | info | A Satellite loads from a stage its Hub doesn't load from (the dbt project's stage computes the hash key just for the Satellite): the stage is added to the Hub's sources, its business keys as the stage hashes them, so the stage keeps the Satellite's parent hash key. | — |
| `dbt.hash_columns_kept` | info | A stage computes hash columns no imported entity computes, and dbt models or tests outside TurboVault read them (they name the column or select all columns of the stage): kept on the source table (`kept_hashed_columns`), so generation keeps writing them. The message names the readers. | Model the readers in TurboVault, or keep maintaining them in dbt. |
| `dbt.hash_columns_dropped` | info | A stage computes hash columns no imported entity computes and no dbt model reads: generation leaves them out. Also a `multi_active_config` whose main hash key nothing computes. | — |
| `dbt.column_unknown` | warning | Columns a model uses that neither the catalog nor the YAML describe: created without a data type (one issue per table). Also a reference table that includes or excludes a column the Satellite's v1 view doesn't have (kept as written). | Provide `catalog.json`, or describe the columns in YAML; check the reference table's `include` / `exclude`. |
| `dbt.prestage_maintained_in_dbt` | warning | A stage reads a model, seed, dbt snapshot or another package's model (the message says which): it becomes a pre-stage whose model stays in the dbt project, so the project must be generated into that dbt project. | — |
| `dbt.sources_without_stage` | info | The source tables of the dbt project no stage reads, listed (up to 10): a pre-stage's or a prejoin's input, or a source only other models read. They are imported without a stage (`generate_stage` off), so sources.yml keeps declaring them (spec D37). | Turn a table's stage on to load the Data Vault from it. |
| `dbt.model_yaml_kept` | info | Models the dbt project describes in its own YAML files (spec D46), counted, with the files (up to 5). TurboVault writes no YAML file for them (`generate_yaml` off on their model outputs), so their descriptions, columns and tests stay in those files. A file TurboVault's generation record lists is TurboVault's: its models aren't counted. | To have TurboVault write a YAML file per model, import with `keep_model_yaml` off (`--replace-model-yaml`) and remove the models' entries from these files. |
| `dbt.model_yaml_replaced` | warning | Imported with `keep_model_yaml` off: the models the project's YAML files describe get TurboVault's YAML file too, so dbt finds them twice until their entries are removed from those files (listed, up to 5). Their tests there aren't imported. | Remove the models' entries from these files when TurboVault's files land, or import with `keep_model_yaml` on. |
| `dbt.setting_suggested` | info | The dbt project suggests a project setting that differs from the project's (one issue each): a value most of its models follow (naming patterns, layer schemas and materializations, the tables' default record source, load date and static part, stage options, the delivery method, default tags, folder patterns, `source_columns: described` where fewer than half the source tables list columns), with how many follow it, or a copy of its `dbt_project.yml` and package files. Also in the report's `project_settings.suggestions`, keyed by runtime config field. | Apply it (CLI: `--apply-settings`) so new entities follow the dbt project; importing again stores less on its models. |
| `dbt.model_not_mapped` | info | A model without a Data Vault call TurboVault maps (marts, unrelated models), or a v1 view of a satellite that isn't imported. It stays in the dbt project. | — |
| `dbt.entity_not_datavault4dbt` | warning | Models without a Data Vault call that sit among the Data Vault: in a folder with a Hub, Link, Satellite, PIT or reference table built with datavault4dbt, or read by one (ref() or a relationships test). They aren't imported and stay in the dbt project; what needs them (a link to one as its Hub) is left out. Models calling a project macro are reported once per macro (located at the macro's file, up to 10 models named; spec D50). A project macro named like a datavault4dbt entity macro (its own `eff_sat_v0`) is reported wherever it is called: the import reads datavault4dbt's macros only. | Build them with datavault4dbt's macros, or keep maintaining them in the dbt project. For the project's own version of a datavault4dbt macro: make it a dispatch implementation (`<adapter>__<macro>`) with datavault4dbt's parameters and call `datavault4dbt.<macro>()` in the models; TurboVault generates `datavault4dbt.<macro>(yaml_metadata=...)`. |
| `dbt.macros_overridden` | info | The dbt project has macros for datavault4dbt's: dispatch implementations (`default__hub`, `snowflake__hash`), which dbt uses for the generated models when they are generated into this dbt project (dispatch searches the project first), and macros only named like datavault4dbt's (`eff_sat_v0`), which the generated models don't call: they call `datavault4dbt.<macro>()` (spec D50). | Generate into this dbt project, or copy its macros; the setting `datavault4dbt_dispatch` (suggested from the project's `dispatch:`) keeps a package of its own in the search order. |
| `dbt.relationships_test_contradicts` | warning | A Link's foreign hash key or a Satellite's parent hash key is named like one Hub's (or Link's) hash key, and its relationships test references another (spec D51). The test applies: the Link references the tested Hub under the column's name, the Satellite hangs on the tested parent (generated with the parent's hash key). Unless the stage hashes another number of columns into the key than the tested Hub has business keys: then the name applies. | Name the column for its Hub or role, not like another Hub's hash key; or fix the test. |
| `dbt.snapshot_v0_maintained_in_dbt` | warning | A `control_snap_v1` model reads a v0 model the project builds without datavault4dbt (spec D52). The control is created from the logic model; its v0 model stays the dbt project's (TurboVault doesn't generate it). | Keep maintaining the v0 model in the dbt project and generate into it, or build it with datavault4dbt's `control_snap_v0` to manage it in TurboVault. |
| `entity.imported_differently` | *Warning.* An entity is imported as another kind than the source gives it: an effectivity satellite (sheet `effectivity_satellite`, or a dbt `eff_sat_v0` model) as its parent hub's or link's effectivity satellite flag, whose name follows the project's naming pattern (the sheet's name and columns are not imported); a PIT then no longer tracks it. From a dbt project also: a second effectivity or record-tracking satellite of one hub or link (TurboVault generates one each; the second is not imported). | Set the effectivity satellite's options on the hub or link. |
| `entity.depends_on_skipped` | warning | An entity needs a stage, Hub or Link that is left out (its error is reported there). | Fix the first error. |

## Schema validation

| Code | Cause | Suggestion |
|------|-------|------------|
| `schema.missing_sheet` | A required sheet/table is absent. | Add the sheet using the Turbovault template. |
| `schema.missing_column` | A required column is missing from a sheet. | Add the listed column to the sheet header row. |
| `schema.unknown_sheet` | A sheet name is not recognized. | Remove or rename the sheet. |
| `schema.unknown_column` | A column header is not recognized. | Remove or rename the column (warning only). |

## Row validation

| Code | Cause | Suggestion |
|------|-------|------------|
| `row.required_value_missing` | A required cell is empty. | Fill the cell at the indicated row. |
| `row.invalid_type` | A cell value cannot be coerced to the expected type. | Correct the value at the indicated row. |
| `row.invalid_enum_value` | A cell value is not one of the allowed options. | Use one of the listed values. |

## Resolution / semantic

| Code | Cause | Suggestion |
|------|-------|------------|
| `entity.duplicate_name` | The same physical name appears twice. | Rename one of the entities to a unique name. |
| `entity.missing_parent` | A satellite's parent hub/link is not defined. | Add the parent entity or fix the parent reference. |
| `entity.missing_reference` | A link, reference table or PIT references a hub/link that is not defined. | Add the hub or remove the reference. |
| `entity.missing_source_column` | A mapping references a source column that does not exist. | Add the column to the source table or fix the mapping. |
| `entity.missing_source_table` | A mapping references a source table identifier that does not exist. | Add the source table or fix the identifier. |
| `entity.invalid_configuration` | An entity is internally inconsistent (e.g. satellite with both hub & link parent), or one of its stored model settings (`model_outputs`) can't be stored: an invalid model name or folder, or a name another model has. That setting is left out; the entity is imported. From a workbook or SQLite file also: a link row's incomplete prejoin (*error*, that mapping is skipped), a prejoined column the same prejoin already takes under another name (*warning*, the link uses that name), two prejoins of a table giving a stage column the same name (*error*, the second one's column is left out), link rows beyond a hub's keys (*warning*, those rows are not imported), a standard link connecting one hub or none, or a non-historized link with no hub and no dependent child key to hash (*warning*, imported as is), the rows of one PIT tracking different entities (*error*, the PIT is skipped) or giving a setting different values (*warning*, the first is used). | Correct the entity definition or the model setting. |
| `entity.depends_on_skipped` | *Warning.* An entity is left out because an entity it depends on can't be imported (a satellite of a skipped link, a PIT tracking a skipped satellite). | Fix the problem reported for that entity. |
| `entity.invalid_name` | A Data Vault name (Hub, Link, Satellite, PIT, reference table, snapshot control, hash key, column, alias, derived column) is not a plain identifier: a letter or `_`, then letters, digits and `_` (letters of any alphabet). Checked for every import source. | Rename it using only letters, digits and `_`, starting with a letter or `_`. |
| `entity.name_case_collision` | Two entity names differ only in case (`hub_Customer`, `HUB_CUSTOMER`); they would become the same dbt model on most warehouses and file systems. | Give each entity a name that differs in more than case. |
| `entity.unusual_source_name` | *Warning.* A source table or column name only works quoted: spaces, hyphens or other special characters, an SQL reserved word, or mixed case. One warning per table. | No change needed if the name is right; check the generated stage compiles. |
| `entity.invalid_source_name` | A source schema, database, table or column name contains a control character, an invisible format character (byte-order mark, zero-width space), a Jinja marker (`{{`, `{%`, `{#`), leading or trailing whitespace, or a quote character (`"` or `` ` ``); no quoting can carry it. | Fix the name in the metadata; it must match the source. |
| `entity.name_reserved_word` | *Warning.* A Data Vault name is an SQL reserved word (`order`, `group`, `user`, …). | Rename it, e.g. add a prefix or suffix. |
| `entity.name_too_long` | *Info.* A Data Vault name has more than 63 bytes (UTF-8; a non-ASCII letter takes 2 or more), which Postgres truncates. Only an info: other warehouses allow longer names, and TurboVault doesn't know the target warehouse. | Shorten it if the project runs on Postgres. |
| `entity.non_ascii_name` | *Warning.* A Data Vault name contains non-ASCII characters (`straße`, `größe`), e.g. a Hub business key named after a source column with an umlaut. datavault4dbt changes the case of column names with Unicode rules (`ß` → `SS`) in some macros and not in others, and Postgres folds only ASCII letters, so on Postgres the generated models can fail (seen in Satellite v1 and stage derived columns with datavault4dbt 2.4.0). Other warehouses are untested. The entity is imported. | On Postgres, use ASCII letters (`ae` for `ä`, `ss` for `ß`); elsewhere check the generated models build. |
| `entity.unusual_display_name` | *Warning.* A source system or subject area name contains characters other than letters, digits, spaces, `-`, `_` and `.`. Its technical name is derived safely, but TurboVault Studio rejects it. | Rename it, e.g. `Sales & Ops` → `Sales and Ops`. |
| `entity.invalid_display_name` | A source system or subject area name starts with `.` (a hidden folder or `..` where a folder pattern spells it out), or contains a control or invisible format character or a Jinja marker. | Rename it. |

These follow TurboVault Studio's naming rules (#451). Invalid names, invalid
source names and case collisions are reported, never renamed. With
`error_strategy="fail_fast"` they stop the import before the plan. In
`best_effort` a Hub, Link, Satellite, PIT, reference table or snapshot control
with `entity.invalid_name` or `entity.name_case_collision` is left out (a skip
with reason `invalid_name`), and so are the entities that depend on it
(`entity.depends_on_skipped`); the rest is imported. Source and display name
errors are only reported: generation leaves their output out
(`validate.name.*`) until they are fixed.

An entity that can't be imported is left out rather than imported
half-resolved, and appears in the plan as a skip with one of these
`skip_reason` values:

| `skip_reason` | Meaning |
|---------------|---------|
| `missing_reference` | A link, reference table or PIT references a hub/link that is not defined, or a prejoin joins on or extracts a column that doesn't exist. |
| `missing_parent` | A satellite's parent hub/link is not defined. |
| `missing_source_table` | A satellite's or prejoin's source table is not defined. |
| `depends_on_skipped` | Something the entity depends on was skipped. |
| `invalid_configuration` | The entity is inconsistent, e.g. a prejoin whose source and target join columns don't line up, or a PIT whose rows track different hubs or links. |
| `invalid_name` | `best_effort` only: the entity's name breaks the naming rules (`entity.invalid_name`) or differs from another only in case (`entity.name_case_collision`). |
| `execute_failed` | Writing the entity failed (see the `execute.*` issue). Only that entity was rolled back. |
| `skip_snapshots` | A PIT, while the import runs with `skip_snapshots`: it needs a snapshot control. An existing PIT is kept. |
| `update_only` | The entity is new and the strategy is `update_only`. |

## Plan stage

These are *info-level* events emitted in dry-run mode so the UI can render
the planned diff. They never block.

| Code | Meaning |
|------|---------|
| `plan.would_create` | The entity would be created. |
| `plan.would_update` | The entity would be updated (with field diffs). |
| `plan.would_delete` | The entity would be deleted (replace_all only). |
| `plan.would_skip` | The entity would be skipped (e.g. update_only with no match). |
| `plan.rejected` | *Error.* The caller's `on_plan` callback stopped the import before anything was written. |

## Execute stage

| Code | Cause | Suggestion |
|------|-------|------------|
| `execute.constraint_violation` | A database constraint blocked the write. | Resolve the conflict and re-run. |
| `execute.unexpected_error` | An unexpected error occurred during write. | Re-run; contact support if it persists. |

## Internal

| Code | Meaning |
|------|---------|
| `internal.bug` | A code path the pipeline considers unreachable was hit. Please file a bug. |
