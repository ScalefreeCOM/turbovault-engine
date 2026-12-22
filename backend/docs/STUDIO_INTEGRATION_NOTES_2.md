# TurboVault Engine — Studio Integration Notes (2)

The handover document for the TurboVault Studio team, second part: every change to the Engine's data model,
generation, import/export and issue codes that Studio may need to reflect in its UI, made after the first
handover. The first part, [`STUDIO_INTEGRATION_NOTES.md`](STUDIO_INTEGRATION_NOTES.md) (items 1–36, up to Engine
0.27.0), is handed over and implemented. Each Engine pull request that changes something Studio-relevant updates this
file.

**Status markers:** **Released** (in an Engine release) · **Merged** (on `main`, not yet released) ·
**In review** (open pull request) · **Planned** (decided, not implemented; field names may still change; the
section is completed when the Engine change lands).

| # | Change | Status | Studio work |
|---|--------|--------|-------------|
| 1 | [Stage hashes as the entities define them; multi-active tables; kept hash columns](#1-stage-hashes-as-the-entities-define-them-multi-active-tables-kept-hash-columns) | Released in 0.28.0 (PR #262) | Fields on source tables, Satellite columns and reference table assignments (migration 0034); stage template refreshed (0035); copy for six import and two validation codes |
| 2 | [Model YAML the dbt project keeps](#2-model-yaml-the-dbt-project-keeps) | Released in 0.28.0 (PR #264) | An import option (`keep_model_yaml`); copy for two import codes |
| 3 | [`config()` values the model computes](#3-config-values-the-model-computes) | Released in 0.28.0 (PR #264) | The expression marker in `ModelOutput.config` (display, editing) |
| 4 | [Sources as the dbt project declares them](#4-sources-as-the-dbt-project-declares-them) | Released in 0.28.0 (PR #264) | Fields on source systems, tables and columns (migration 0036); a setting (`source_columns`); stage template refreshed (0037); generated `sources.yml` changes for every project; copy for one validation code |
| 5 | [Quoted payload names; relationships tests](#5-quoted-payload-names-relationships-tests) | Released in 0.28.0 (PR #265) | A field on Satellite columns (migration 0038); a setting (`test_arguments`); templates refreshed (0039); generated Link and Satellite YAML changes for every project; copy for one validation code |
| 6 | [Project macros, tested hash keys, snapshot controls in dbt, kept files](#6-project-macros-tested-hash-keys-snapshot-controls-in-dbt-kept-files) | Released in 0.28.0 (PR #266) | Fields on snapshot controls and PITs (migration 0040); a setting (`keep_unchanged_files`); the empty-list marker in `ModelOutput.config`; copy for three import codes, one generation and one write code |
| 7 | [YAML column names from the project's variables; default descriptions; single tests off](#7-yaml-column-names-from-the-projects-variables-default-descriptions-single-tests-off) | In review (PR #267) | Two settings (`tests`, `default_descriptions`); templates refreshed (0041); generated model YAML changes for every project (Satellite v1, PIT, record-tracking Satellite, reference Hub); template helpers |
| 8 | [Folder materializations of a kept `dbt_project.yml`](#8-folder-materializations-of-a-kept-dbt_projectyml) | In review (PR #267) | Copy for one generation code |
| 9 | [Large projects: previews built from the entity's part; faster generation and import](#9-large-projects-previews-built-from-the-entitys-part-faster-generation-and-import) | In review (PR #…) | Pass `build_selected_only=True` in entity previews |

---

## 1. Stage hashes as the entities define them; multi-active tables; kept hash columns

**Status:** Released in 0.28.0 (PR #262). Background: spec D38–D45 in
[`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md).

### Data model (migration `0034_stage_fidelity`)

| Model | Field | Type | Meaning |
|-------|-------|------|---------|
| `SourceTable` | `multi_active_key` | JSON list of column names, default `[]` | The table is multi-active: the columns that tell a key's rows apart. |
| `SourceTable` | `multi_active_main_hashkey` | string, default `""` | The hash key the multi-active rows belong to (a Hub's or Link's hash key the stage computes). |
| `SourceTable` | `kept_hashed_columns` | JSON object, default `{}` | Hash columns the stage computes for dbt models outside TurboVault, in datavault4dbt's `hashed_columns` format (`name: [columns]` for a hash key, `name: {is_hashdiff: true, columns: [...], exclude_columns: bool}` for a hash diff). Written by the dbt import on every import. |
| `SatelliteColumn` | `hashdiff_sort_order` | positive integer, nullable | The column's place in the hash diff. Empty: after the columns that have one, in column order. |
| `ReferenceTableSatelliteAssignment` | `include_other`, `exclude_other` | JSON list of column names, default `[]` | Columns of the Satellite's v1 view that aren't payload columns (its hash diff, load end date, is-current flag), included or excluded by name. |

JSON export and import: `source_tables[].multi_active_key`, `multi_active_main_hashkey`, `kept_hashed_columns`;
`satellites[].columns[].hashdiff_sort_order`. A field left out of an imported JSON keeps the stored value; `[]` /
`{}` empties the list and object fields, `null` the others. Reference tables have no new JSON keys: their `include_columns` / `exclude_columns` hold
names, and a name that isn't a satellite column goes to `include_other` / `exclude_other`. The stage definition
(`StageDefinition`, also passed to templates) has a new `kept_hashed_columns` list (`KeptHashColumnDef`: `name`,
`is_hashdiff`, `columns`, `exclude_columns`); `multi_active_config.multi_active_key` is now always a list.

### Generation (generated output changes)

- **Multi-active stages.** `multi_active_config` comes from the source table's two fields; what they leave empty
  comes from the table's first multi-active Satellite (by name): its multi-active key columns and its parent's hash
  key, a Hub's or a Link's. Fixes: every key column is written (only the first was); the main hash key is the
  Satellite's parent's (it was the stage's first hash key); multi-active Satellites on Links work. A single key is
  written as a string, several as a list.
- **Hash diffs** hash their columns in `hashdiff_sort_order`, then the others in column order. datavault4dbt
  doesn't sort them, so the order is part of the value.
- **Kept hash columns** are written into the stage's `hashed_columns`, after the entities' columns; a name an
  entity computes in the stage wins.
- **Reference tables** add `include_other` / `exclude_other` to a Satellite's `include` / `exclude`.
- **Stage template.** Migration `0035_refresh_templates_stage_hashes` replaces unedited workspace copies of the
  0.24–0.27 stage template (as `0032` did for Hubs). An edited copy that doesn't write a stage's kept hash columns
  gets `render.template_outdated` (TPL_003) naming them; it also keeps the old multi-active bugs. Studio-stored
  stage templates need the same update.

### Validation (new codes, both errors)

- `validate.stage.missing_hashkey`: a Satellite's stage doesn't compute its parent hash key, or the multi-active
  main hash key isn't computed in the stage.
- `validate.satellite.no_hashdiff_columns`: a standard Satellite has columns but none in delta detection.

### dbt import

- Every hash value is computed from its entity (Hub business keys, Link Hubs and dependent child keys, Satellite
  columns in delta detection). Where the dbt project's stage hashes something else: `dbt.hash_inputs_differ`
  (warning; now also for Link hash keys and hash diffs).
- A Link's Hub references take the order the first stage hashes them in: `dbt.link_hub_order` (info).
- A hash diff's order differing from the payload's sets `hashdiff_sort_order`. A hash diff hashing none of the
  payload: all columns detect changes (warning).
- A Satellite on a stage its Hub doesn't load from: the stage becomes a source of the Hub,
  `dbt.hub_source_added` (info).
- A stage's `multi_active_config` goes onto the source table, also without an imported multi-active Satellite;
  dropped when nothing computes its hash key.
- Hash columns read by dbt models outside TurboVault: `kept_hashed_columns`, `dbt.hash_columns_kept` (info,
  names the readers); the others are dropped, `dbt.hash_columns_dropped` (info).
- A macro argument left out or passed as none takes datavault4dbt's default. Changes one result: a Satellite v1
  view without `add_is_current_flag` is imported with `v1_add_is_current_flag = false` (it was true). Satellites
  created in TurboVault keep true.
- Reference tables: include/exclude names of the v1 view's own columns go to `include_other` / `exclude_other`;
  an unknown name is kept as written, with `dbt.column_unknown` (warning). Names match case-insensitively.

**Studio:**
- Source table form: a "Multi-active" section: the key columns (multi-select of the table's columns) and the main
  hash key (choice of the hash keys of the Hubs and Links loading from the table). Empty means: from the
  multi-active Satellite.
- Source table: show `kept_hashed_columns` read-only ("kept for dbt models outside TurboVault"); the next dbt
  import replaces them.
- Satellite columns grid: an optional "Hash diff position" column (`hashdiff_sort_order`), or drag-to-order of the
  delta detection columns.
- Reference table assignment: let include/exclude pick the v1 view's hash diff, load end date and is-current
  columns too (`include_other` / `exclude_other`).
- Copy for `dbt.link_hub_order`, `dbt.hub_source_added`, `dbt.hash_columns_kept`, `dbt.hash_columns_dropped`,
  `validate.stage.missing_hashkey`, `validate.satellite.no_hashdiff_columns`; the extended `dbt.hash_inputs_differ`
  and `dbt.column_unknown`.

---

## 2. Model YAML the dbt project keeps

**Status:** Released in 0.28.0 (PR #264). Background: spec D46 and §9.8 in
[`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md).

dbt projects often describe their models in shared YAML files (a folder's `_models.yml`). TurboVault writing its
own YAML file per model would define those models twice in dbt.

### Import option

`DbtSource.keep_model_yaml: bool = True` (CLI `turbovault import --keep-model-yaml` / `--replace-model-yaml`).

- **On (default):** a model whose dbt node has a `patch_path` in a file of the project gets
  `ModelOutput.generate_yaml = false`. TurboVault writes no YAML for it; its description, columns and tests stay in
  the project's file. Info `dbt.model_yaml_kept`: "N models keep the YAML the dbt project describes them in (M
  files: ...)".
- **Off:** models get TurboVault's YAML file like new models (`generate_yaml` empty = the project's per-kind
  setting). Warning `dbt.model_yaml_replaced` lists the project's files: their entries for these models must be
  removed, or dbt finds the models twice. Tests in those files aren't imported.
- A YAML file that TurboVault's generation record (`.turbovault/generated.json`) lists is TurboVault's own: such a
  model is treated like a new one in both modes.

Model outputs are replaced wholesale on import, so `generate_yaml` is set (or emptied) on every import.

**Studio:**
- dbt import dialog: a checkbox "Keep the dbt project's YAML files for their models" (default on), with the hint
  that off means removing the models' entries from those files by hand.
- Copy for `dbt.model_yaml_kept` (info) and `dbt.model_yaml_replaced` (warning).
- Model output form: `generate_yaml` already exists (item 31 of the first notes); an imported model may now arrive
  with it off.

---

## 3. `config()` values the model computes

**Status:** Released in 0.28.0 (PR #264). Background: spec D47 and §9.8.

A model may compute a `config()` value: `post_hook=my_macro(flag=false)`, `enabled=var('load_x')`. dbt's manifest
records such a value as text, indistinguishable from a string; written back as a string, a hook would run the
macro's text as SQL. The import now reads the model's own `config(...)` call.

### Stored form

In `ModelOutput.config` (the JSON object of further dbt settings), a computed value is stored as

```json
{"post_hook": {"__expression__": "my_macro(\n    flag=false\n)"}}
```

with the argument's text exactly as the model writes it (line breaks kept). In a list (hooks), only the computed
items are such objects: `{"pre_hook": ["select 1", {"__expression__": "my_macro(1)"}]}`. Literal values stay plain
JSON values as before. The dedicated settings (materialized, alias, schema, database, tags) never hold one.

### Generation

`config()` writes an expression's text unquoted (`post_hook=my_macro(...)`), so dbt evaluates it as the original
model did.

**Studio:**
- Settings editor for a model output's `config`: show an expression as code (e.g. a Jinja badge plus the text), not
  as an object with a `__expression__` key. Editing: a "Jinja expression" toggle per value stores
  `{"__expression__": text}`; off stores a plain string.
- Validation on save: an expression object has exactly the one key and a string value.

---

## 4. Sources as the dbt project declares them

**Status:** Released in 0.28.0 (PR #264). Background: spec D48 and §9.8.

TurboVault writes the sources files of the dbt projects it generates. An imported project's sources now come back
the way the project declared them: the source's name as written, its file, the warehouse table of each table,
freshness and other properties, and the tests.

### Data model (migration `0036_dbt_sources`)

| Model | Field | Type | Meaning |
|-------|-------|------|---------|
| `SourceSystem` | `dbt_source_name` | string, default `""` | The dbt source's name where it differs from the lowercase name TurboVault derives (`Webshop`; empty: `webshop`). `source()` calls are case-sensitive. |
| `SourceSystem` | `sources_file` | string (500), default `""` | The file the dbt source is written into, relative to the dbt project (`models/sources/webshop.yml`). Systems naming the same file are written into it together. Empty: `<sources folder>/source__<name>.yml` as before. |
| `SourceSystem` | `dbt_properties` | JSON object, default `{}` | Further properties of the dbt source, written into its entry as stored (e.g. `{"loader": "fivetran", "config": {"freshness": {...}}}`). |
| `SourceTable` | `identifier` | string, default `""` | The warehouse table dbt reads (dbt's `identifier`) where it differs from the table's name. |
| `SourceTable` | `dbt_properties` | JSON object, default `{}` | Further properties of the dbt source table (freshness, `loaded_at_field`, `loaded_at_query`, meta, tags, quoting, external, other configs). |
| `SourceTable` | `data_tests` | JSON list, default `[]` | The table's tests, entries as dbt lists them (`"not_null"` or `{"dbt_utils.expression_is_true": {"arguments": {...}, "config": {...}}}`). |
| `SourceColumn` | `data_tests` | JSON list, default `[]` | The column's tests, same form. |

Keys TurboVault writes itself are ignored in `dbt_properties`: on a system `name`, `description`, `database`,
`schema`, `tables`; on a table `name`, `identifier`, `description`, `columns`, `data_tests`, `tests`.

JSON export and import: `sources[].dbt_source_name`, `sources_file`, `dbt_properties`;
`sources[].tables[].identifier`, `dbt_properties`, `data_tests`; `...columns[].data_tests`. A field left out keeps
the stored value; `null`/`""` empties the names and the file, `{}`/`[]` the properties and tests.
`StageDefinition` (template context) has `dbt_source_name` (always filled: the declared name, else the lowercase
one) and `source_identifier` (the table's `identifier`, else empty; SQLMesh stages read that table);
`PrejoinDefinitionExport` has `target_dbt_source_name` (output only).

### Setting

`output.source_columns`: `all` (default) or `described`. With `described`, a dbt source lists only the columns that
have a description or a test (a dbt project's sources often list none). Runtime config `source_columns`; the dbt
import suggests `described` (`dbt.setting_suggested`, "N of M source tables list their columns") where fewer than
half the project's source tables list columns; `--apply-settings` writes it to `output.source_columns`.

### Generation (generated output changes)

- **Every project:** a source table without a description gets none (it was "Source table from X"). A table
  without columns gets no `columns:` key (it was written empty, which dbt rejects).
- One sources file per `sources_file` (several sources in one file), else per system as before.
- The source's `name:` is `dbt_source_name` when set. The stage's `source_model` and a prejoin's `src_name` use it
  too. A table's quoting check uses its `identifier` when it has one.
- `identifier:`, `dbt_properties` (block YAML, a multi-line `loaded_at_query` as a literal block), `data_tests:`
  on tables and columns.
- **Stage template:** migration `0037_refresh_templates_dbt_sources` replaces unedited copies of the previous stage
  template. An edited copy without `dbt_source_name` gets `render.template_outdated` (TPL_003) naming the declared
  source name where it differs. Studio-stored stage templates need the same update.
- **Writing into a dbt project:** when TurboVault replaces a project's own YAML file (the source's file), the
  file's other entries (`models:`, `seeds:`, ...) are kept in `<file>__kept.yml` too, not only source tables
  (`write.sources_kept`, message reworded).

### Validation (new code, error)

- `validate.source.sources_file_invalid`: `sources_file` is absolute, leads out of the project (`..`), or isn't a
  `.yml`/`.yaml` file. (Also fixed: a source system without tables, or without a schema, crashed validation
  instead of reporting `validate.source.no_tables` / `no_schema`.)

### dbt import

- Fills all of the above from the manifest. A value all tables of a source share (e.g. freshness) goes onto the
  source; the rest stays on the table. Where dbt reads them follows the manifest's dbt version: from dbt 1.10,
  freshness, `loaded_at_field`, `loaded_at_query`, meta and tags go under `config:`; before, they are top-level.
- Tests: the root project's generic tests on the source tables, with arguments (under `arguments:` from dbt 1.12
  or where the project's `require_generic_test_arguments_property` flag is on) and config. Singular tests stay in
  the project.
- A source table reading another warehouse table no longer gets `dbt.parameter_unsupported`.

**Studio:**
- Source system form: "dbt source name" (placeholder: the lowercase name) and "Sources file" (relative path,
  validated like above), plus a JSON editor (or read-only view) for "Further dbt properties".
- Source table form: "Warehouse table (identifier)", "Further dbt properties" (JSON), "Tests" (read-only list at
  first).
- Source column grid: a "Tests" column (read-only at first).
- Project settings: `source_columns` (All columns / Only described columns).
- Copy for `validate.source.sources_file_invalid`; the reworded `write.sources_kept`.
- Generated output preview: sources files are no longer one per system when systems share a file.

---

## 5. Quoted payload names; relationships tests

**Status:** Released in 0.28.0 (PR #265). Background: spec D49 and D34 in
[`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md); "Tests" in
[`06_dbt_generation.md`](06_dbt_generation.md).

Two changes to the generated dbt output. Links and Satellites now test their references (`relationships`
tests), for every project that generates tests. And a standard Satellite's payload column can carry identifier
quotes for a name that is a reserved word on the warehouse (`[from]` on SQL Server and other T-SQL warehouses): datavault4dbt's
`sat_v0` writes its payload as given on every warehouse but Snowflake, while its other macros quote names
themselves.

### Data model (migration `0038_satellite_payload_quoting`)

| Model | Field | Type | Meaning |
|-------|-------|------|---------|
| `SatelliteColumn` | `payload_quoting` | string choice, default `""` | Standard Satellites: the quotes `sat_v0` writes around the column's name. `""` none, `brackets` (`[from]`: SQL Server and other T-SQL warehouses), `double_quotes` (`"from"`), `backticks` (`` `from` ``). Other Satellite types ignore it. |

JSON export and import: `satellites[].columns[].payload_quoting`. A field left out keeps the stored value; `""`
sets none. Export model (template context): `SatelliteColumnDef.payload_quoting`, and
`LinkHubReferenceDefinition.hub_hashkey` (the Hub's hash key name, output only: the relationships tests' `field`).

### Setting

`output.test_arguments`: `top_level` (default) or `nested`. Where the generated tests' arguments (`to`, `field`)
go: top-level, which every dbt version reads (dbt 1.10+ warns that it is deprecated), or under `arguments:`, which
dbt 1.12+ expects (1.10 and 1.11 only with the flag `require_generic_test_arguments_property`). Runtime config
`test_arguments`; dbt only. The dbt import suggests it (`dbt.setting_suggested`) from the project's
`require_generic_test_arguments_property` flag, else its dbt version (`nested` from 1.12; neither known: no
suggestion); `--apply-settings` writes it to `output.test_arguments`.

### Generation (generated output changes)

- **Every project with tests on (`generate_tests`):** a Link's foreign hash keys (standard and non-historized
  Links) get a `relationships` test on their Hub's hash key; a Satellite's parent hash key (standard,
  multi-active, non-historized, effectivity, record-tracking) one on its parent Hub or Link; a reference
  Satellite's reference keys one on the reference Hub's columns. The YAML file of every Link and Satellite
  changes. With tests off, none.
- Template helpers: the global `relationships_test(model, field, test_arguments)` (returns the entry, for
  `yaml_block`), the variable `test_arguments` (anyone else rendering a template gets `top_level`), the filter
  `quote_identifier(style)`.
- **Standard Satellite (`sat_v0`):** a column with `payload_quoting` is listed quoted, `- "[from]"`.
- **Templates:** migration `0039_refresh_templates_quoting_relationships` replaces unedited copies of the standard
  Satellite SQL template and the YAML templates of Links (standard, non-historized) and Satellites (standard,
  multi-active, non-historized, effectivity, record-tracking, reference). An edited standard Satellite SQL copy
  that doesn't write the quoting gets `render.template_outdated` (TPL_003) naming the quoted names. An edited YAML
  copy keeps writing no relationships tests, without a warning. Studio-stored templates need the same update.

### Validation (new code, warning)

- `validate.satellite.payload_reserved_word` (SAT_005): a standard Satellite's payload column (its target name,
  else its source column's) is named like an SQL reserved word and has no payload quoting.

### dbt import

- A column name wholly in brackets, double quotes or backticks is read as the name without them, in every
  macro argument naming columns. A standard Satellite's payload keeps the quoting in `payload_quoting`. (A Hub
  whose business keys a project wrote quoted, `'"Index"'`, was left out before.)
- A Link whose foreign hash key matches several Hubs comes back where the project has a relationships test on
  the column (D34). TurboVault's own generated projects now always have one.
- Suggests `test_arguments` (above).

**Studio:**
- Satellite column grid (standard Satellites): a "Payload quoting" dropdown (None / Brackets `[name]` / Double
  quotes `"name"` / Backticks `` `name` ``); hidden or disabled for other Satellite types.
- Project settings (dbt): `test_arguments` (Top-level / Under `arguments:`).
- Copy for `validate.satellite.payload_reserved_word`.
- Template editor: document `relationships_test`, `test_arguments` and the `quote_identifier` filter with the
  template variables (`export_model_template_context`).
- Generated output preview: Link and Satellite YAML files now carry relationships tests.

---

## 6. Project macros, tested hash keys, snapshot controls in dbt, kept files

**Status:** Released in 0.28.0 (PR #266). Background: spec D50–D53 in
[`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md).

Five changes, from the first customer project imported: how the dbt import treats a project's own macros, a
relationships test that contradicts a hash key's name, a snapshot control whose dates the dbt project builds
itself, PITs reading satellites' v1 views, and generating into a dbt project without rewriting files TurboVault
would only reformat.

### Data model (migration `0040_snapshot_v0_in_dbt_pit_satellite_v1`)

| Model | Field | Type | Meaning |
|-------|-------|------|---------|
| `SnapshotControlTable` | `v0_maintained_in_dbt` | boolean, default `false` | The control's v0 model (the snapshot dates) is a model of the dbt project, e.g. a calendar of its own. TurboVault doesn't generate it, only the logic model (v1) reading it with `ref()`. Its name is the control's `snapshot_control_v0` model output (`ModelOutput.model_name`); without one, `<name>_v0`. Start date, end date and daily time are unused then (the start date is no longer required for it). |
| `PIT` | `reads_satellite_v1` | boolean, default `false` | The PIT lists its satellites' v1 views (load end dates) instead of their v0 models. A satellite without a v1 view (type without one, `create_v1_view` off, or the project setting off) is listed by its v0 model. |

JSON export and import: `snapshot_controls[].v0_maintained_in_dbt`, `pits[].reads_satellite_v1`. A field left out
of an imported JSON keeps the stored value. Export model (template context): `SnapshotControlDefinition.v0_maintained_in_dbt`,
`PITDefinition.reads_satellite_v1`; `PITDefinition.satellite_models` holds the names the PIT lists (v1 or v0).
Django admin: both fields in their entity's form.

### Model output config: the empty-list marker

`ModelOutput.config` may now hold a setting as an empty list where TurboVault's template writes the setting by
default and the model must not have it. In use: a PIT's `{"post_hook": []}`, which leaves out the
`datavault4dbt.clean_up_pit(...)` post-hook the PIT template writes. The dbt import stores it for a PIT whose
dbt project gives it no post-hook. Generation drops the key from the `config()` block (only where the template has
a default for it; elsewhere an empty list is written as it is).

**Studio:** in the model output editor, show `post_hook: []` on a PIT as "no post-hook (TurboVault's clean-up
hook left out)" rather than an empty value, and let the user remove it to get the default back.

### Setting

`output.keep_unchanged_files`: boolean, default `false`; runtime config `keep_unchanged_files`; dbt only.
Generating into a folder that already has a model file, the file is kept where it builds what TurboVault generates
in another format:
- both files render to one call of the same datavault4dbt macro;
- the same parameters, once `yaml_metadata` is resolved, the macro's defaults are applied and the notations
  datavault4dbt accepts for one value are unified (a list of one, `source_models` as a name, list or mapping, hash
  diffs, payloads, a stage's hashed and derived columns);
- the same `config()` arguments (also `config({...})`);
- no SQL of their own besides comments; a file using `is_incremental()` is always replaced.

A kept file is recorded in `.turbovault/generated.json` with its own checksum, so later runs treat it as
TurboVault's. The dbt import suggests the setting (`dbt.setting_suggested`) where the imported models' files
weren't written by TurboVault; `--apply-settings` writes it to `output.keep_unchanged_files`. The write stage's
progress events say `Kept <path>` (detail `{"path", "kept": true}`) for a kept file. A kept file has no
`checksum` in the report's artifacts (like a write-once file that existed): it wasn't written.

**Studio:** a project setting (dbt), "Keep files that only differ in format". Studio's delivery generates into a
copy of the repository, so kept files simply don't show up in the delivery's diff.

### Generation

- **Snapshot control with `v0_maintained_in_dbt`:** only the logic model (`control_snap_v1`) is written, reading
  the v0 model by its name. New warning `render.snapshot_control.v0_maintained_in_dbt` (PST_002): the dbt project
  must contain the v0 model. Generating into an existing dbt project, only when it has no model, seed or
  snapshot of that name (like `render.prestage.maintained_in_dbt`).
- **PIT with `reads_satellite_v1`:** `sat_names` lists the v1 views (see above).
- **PIT with `post_hook: []`:** no `clean_up_pit` post-hook.

### Write (new code, info)

- `write.files_kept_unchanged`: the model files kept with `keep_unchanged_files`, counted, up to 5 named;
  `location.paths` lists all.

### dbt import

- **Project macros (D50).** A model calling a project macro is rendered only where the macro reaches a
  datavault4dbt entity macro (directly or through other project macros); one calling only helpers
  (`is_list`, `escape_column_names`) no longer fails with `dbt.model_render_failed`. Models among the Data Vault
  that aren't imported are grouped: one `dbt.entity_not_datavault4dbt` (warning) per project macro, located at
  the macro's file (`location.file`), naming up to 10 models ("and N more"). A project macro named like a
  datavault4dbt entity macro (its own `eff_sat_v0`) gets one wherever it is called, with the suggestion to make
  it a dispatch implementation (`<adapter>__<macro>`). Studio's issue list shows fewer but larger warnings.
- **`dbt.macros_overridden`** (info) now tells dispatch implementations (which apply to the generated models)
  from macros only named like datavault4dbt's (which don't); its suggestion only comes with the former.
- **Relationships tests win over hash key names (D51).** New warning `dbt.relationships_test_contradicts`: a
  Link's foreign hash key or a Satellite's parent hash key named like one Hub's hash key and tested as another's.
  The test applies (the Link references the tested Hub with the column as its alias; the Satellite hangs on the
  tested parent), unless the stage hashes another number of columns into it than the tested Hub has business
  keys. `dbt.link_hub_ambiguous` and `dbt.reference_unresolved` messages may end with a suggested Hub
  ("Probably 'X': the stage 'S' hashes the same columns into 'hk'").
- **Snapshot control on the project's own dates (D52).** New warning `dbt.snapshot_v0_maintained_in_dbt`: a
  `control_snap_v1` model reads a v0 model built without datavault4dbt. The control is created from the logic
  model, with `v0_maintained_in_dbt` on. The PITs reading it are imported now (they were left out).
- **PITs** listing their satellites' v1 views get `reads_satellite_v1`; a PIT without the clean-up post-hook
  gets `post_hook: []`. A PIT whose hook names the logic model by a stored name (a renamed `control_snap_v1`)
  no longer stores the hook as its own: generation writes that name anyway.
- **Kept model YAML and tags (D53).** A model whose YAML file the project keeps (`keep_model_yaml`) stores only
  the tags of its folder and `config()` call; before, the YAML file's tags were stored too and written into
  `config()`. Fewer models get stored tags on re-import.
- Suggests `keep_unchanged_files` (above).

**Studio:**
- Snapshot control form: a "v0 model maintained in the dbt project" checkbox; with it, show the v0 model name
  (the `snapshot_control_v0` output) and grey out start date, end date and daily time.
- PIT form: a "Lists the satellites' v1 views" checkbox.
- Project settings (dbt): `keep_unchanged_files`.
- Copy for `dbt.relationships_test_contradicts`, `dbt.snapshot_v0_maintained_in_dbt`,
  `render.snapshot_control.v0_maintained_in_dbt` and `write.files_kept_unchanged`; updated meaning of
  `dbt.entity_not_datavault4dbt` and `dbt.macros_overridden`.
- Delivery: a project imported from dbt may have files the delivery doesn't touch where only the format
  differed (with the setting on).


---

## 7. YAML column names from the project's variables; default descriptions; single tests off

**Status:** In review (PR #267). Background: spec D54–D56 in
[`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md); "Tests" and "Column names and
descriptions in the YAML" in [`06_dbt_generation.md`](06_dbt_generation.md).

Three changes to the generated models' YAML files, from a developer testing the first customer project:
- the columns datavault4dbt adds are named as the project's datavault4dbt variables name them (they were always
  `ldts`, `rsrc`, ...);
- the generic descriptions can be turned off;
- each generated test can be turned off on its own.

No data model change.

### Settings

| Setting | Type | Default | Meaning |
|---------|------|---------|---------|
| `output.tests` | mapping of test key to boolean | `{}` | Turns single generated tests off, e.g. `{hash_key_not_null: false}`. Tests left out are on; `output.generate_tests: false` still turns all off. An unknown key is rejected when the config is validated. |
| `output.default_descriptions` | boolean | `true` | Off: a model or column without a stored description gets none (instead of "Load date timestamp", "Hash key for customer_h", ...). The columns are still listed, with their tests. |

Runtime config `tests`, `default_descriptions`; both dbt only. The keys of `output.tests`:

| Key | Test |
|-----|------|
| `hash_key_unique`, `hash_key_not_null` | A Hub's and a Link's own hash key; `not_null` also a PIT's tracked hash key |
| `business_key_unique`, `business_key_not_null` | A Hub's business keys (`not_null`); a reference Hub's keys (`unique` only where the Hub has one key) |
| `foreign_key_not_null`, `foreign_key_relationships` | A Link's foreign hash keys; `relationships` to the Hub's hash key |
| `parent_key_not_null`, `parent_key_relationships` | A Satellite's parent hash key, a reference Satellite's reference keys; `relationships` to the parent |
| `dimension_key_unique`, `dimension_key_not_null` | A PIT's dimension key |
| `snapshot_date_unique`, `snapshot_date_not_null` | A snapshot control's snapshot date |

The keys are the `GeneratedTest` literal in `engine/services/config_schema.py`.

### Generation (generated output changes)

- **Column names.** The YAML files name the columns datavault4dbt adds as the project's variables do:
  `datavault4dbt.ldts_alias`, `rsrc_alias`, `ledts_alias`, `sdts_alias`, `is_current_col_alias`,
  `is_active_alias`, `stg_alias`. These come from the project's `global_vars`, or from the `dbt_project.yml` of the
  dbt project generated into when TurboVault keeps it. Without them, datavault4dbt's defaults: `ldts`, `rsrc`,
  `ledts`, `sdts`, `IS_CURRENT`, `is_active`, `stg`. A value that is a Jinja expression or empty is ignored (the
  default applies). An entity's own alias wins:
  - a Satellite v1's `ledts_alias`;
  - an effectivity Satellite's `is_active_alias` (before: always `is_active`);
  - a snapshot control's `sdts_alias` (before: always `sdts`).

  A project with those variables (like an imported one that sets `ldts_alias: load_date`) gets different names in
  the YAML of stages, Hubs, Links, Satellites, PITs and snapshot controls. A project without them keeps its names,
  apart from the models below.
- **Every project:** some models' YAML now lists the columns datavault4dbt writes:
  - **Satellite v1 view:**
    - the record source column is new;
    - the load end date is `ledts` (was `load_end_date`), or the view's `ledts_alias`;
    - the is-current flag is `IS_CURRENT` (was `is_current`), and it's left out with `v1_add_is_current_flag` off;
    - the payload is left out with `v1_include_payload` off (standard and effectivity Satellites; multi-active and
      reference v1 views always have it, as their SQL does);
    - the default description says "(with load end dates)" instead of "(with load_end_date)".
  - **PIT:**
    - per satellite model it reads, `hk_<model>` and `ldts_<model>` (was `<satellite>_ldts` and `<satellite>_ledts`);
    - `type` with a PIT type;
    - the record source with a custom record source.
  - **Record-tracking Satellite:** the stage column (`stg`) instead of `ledts` and `tracking_status`.
  - **Reference Hub:** `unique` on a key only where the Hub has one key. Before, each key of a composite key got
    one, a test that fails.
- **Descriptions:** with `default_descriptions` off, only stored descriptions are written.
- **Tests:** with `tests`, the tests turned off are left out. A column without tests has no `data_tests:` key.
- **Template helpers** (Jinja globals; anyone else rendering a template gets the defaults in brackets):
  - `data_tests(column, *tests)`: returns the tests the project keeps, for `yaml_block`. `column` is the column
    kind (`hash_key`, `business_key`, `foreign_key`, `parent_key`, `dimension_key`, `snapshot_date`); a test is a
    name or a mapping like `relationships_test(...)`, and `none` is skipped.
  - `generated_tests` (`{}`): the `output.tests` mapping.
  - `dv_columns` (datavault4dbt's defaults): the column names, `dv_columns.ldts`, `.rsrc`, `.ledts`, `.sdts`,
    `.is_current`, `.is_active`, `.stg`.
  - `default_descriptions` (`true`).

  `generate_tests` stays.
- **Templates:**
  - Migration `0041_refresh_templates_yaml_columns_tests` replaces unedited copies of all 16 dbt YAML templates.
  - An edited copy keeps rendering as before: the old names, every test, every description. There is no warning.
  - Studio-stored templates need the same update.

### dbt import

No change. An imported project's datavault4dbt variables were already kept in the generated `dbt_project.yml`.
They now also name the YAML columns, so its generated YAML matches its own.

**Studio:**
- Project settings (dbt):
  - "Generated tests": one switch per key of `output.tests`, grouped by column kind, all on by default. Store only
    the keys turned off; disable the switches while `generate_tests` is off.
  - "Default descriptions" (`default_descriptions`).
- Template editor: document `data_tests`, `generated_tests`, `dv_columns` and `default_descriptions` with the
  template variables, and that custom YAML templates should use `data_tests(...)` rather than test lists of their
  own.
- Generated output preview: Satellite v1, PIT, record-tracking Satellite and reference Hub YAML files change for
  every project. The column names in all YAML files change for projects with datavault4dbt alias variables.

---

## 8. Folder materializations of a kept `dbt_project.yml`

**Status:** In review (PR #267). Background: spec D57 in
[`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md); "Generating into an existing dbt
project" in [`06_dbt_generation.md`](06_dbt_generation.md).

Generating into an existing dbt project (Studio's delivery generates into a copy of the repository), TurboVault keeps
the project's `dbt_project.yml`. A model in a folder that file configures takes the folder's settings instead of its
layer's. Nothing said so when the folders build a model otherwise than TurboVault's layer setting says: the first
customer project's stages would have become tables, and its snapshot control logic model a view.

No data model change, no setting, no change to the generated files.

### Generation (new code, warning)

- `render.project_materialization_differs` (legacy code `PRJ_004`): models whose `config()` sets no
  materialization, in folders the kept `dbt_project.yml` configures, get another materialization there than their
  layer's setting (`staging_materialization`, `raw_vault_materialization`, `business_vault_materialization`,
  `control_materialization`), or none (dbt builds a view).
  - One per layer and value. The message names the folders that set the value (else the models' folders), the
    number of models, up to 5 names, and the fix: set `+materialized` on those folders, or change the layer setting.
  - A value dbt computes (`"{{ ... }}"`) isn't compared.
  - Only when the `dbt_project.yml` is kept (`render.project_files_kept`); a project TurboVault writes the file for
    never gets it.
  - Entity: `project` / `dbt_project.yml`, like `render.project_needs_vars`.
- `render.project_files_kept`'s message is more precise: a model in a folder the `dbt_project.yml` doesn't configure
  carries its layer's schema and materialization in `config()`. Before it said "where they give it none", but a folder
  with any setting counts as configured.

**Studio:**
- Copy for `render.project_materialization_differs`. In the delivery review it matters: it means tables become views
  (or the other way round) at the next `dbt run`.

---

## 9. Large projects: previews built from the entity's part; faster generation and import

**Status:** In review (PR #…). Background: "Building only what a preview needs" in
[`07_generation-pipeline.md`](../../docs/04_concepts/07_generation-pipeline.md); tracking:
`product_development_milestones` #472.

On a project of 2,000 entities, a preview of one entity took about 27 s and a generation about 31 s: the build asked
for each source table's rows on its own (about 83,000 queries), rendering parsed every YAML value, and every preview
built the whole project.

No data model change, no migration, no setting, no issue code. The generated files are the same (dbt and SQLMesh,
compared file by file at 500 and 2,000 entities), and so is an imported project.

### Generation

- The build reads a project's stage rows once (63 queries for any size), rendering keeps YAML's quoting answer per
  value, and the check for models defined twice reads TurboVault's own YAML only when the folder has other YAML.
- New `GenerationOptions.build_selected_only` (default off): with an `only_entities` selection, the build reads only
  the selected entities, what their models need and the stages and sources they load from. Names are still checked
  against the whole project, so the entities' models and issues are those of a whole-project build. Issues about the
  rest of the project aren't reported: the entities that depend on a left-out one, other stages' render warnings.
- `generated_models` (an entity's models) builds this way.

### Import

- The executor no longer reads model outputs and many-to-many members of the rows it has just inserted.

### Measured (2,000 entities, a resource-limited deployed-like stack, on the worker)

| | 0.29.0 | This change |
| --- | ---: | ---: |
| Entity preview | 26.8 s | 0.3 s |
| An entity's models (`generated_models`) | 28.0 s | 0.2 s |
| Every model of the project (`project_models`) | 29.5 s | 5.5 s |
| dbt generation | 31.2 s | 6.9 s |
| Import review / apply | 7.6 s / 20.1 s | 6.3 s / 19.1 s |

**Studio:**
- Entity previews (`render_entity_preview`): pass `build_selected_only=True` with the entity selection. Without it a
  preview still builds the whole project.
- Raise `turbovault-engine` to the release with this change.
