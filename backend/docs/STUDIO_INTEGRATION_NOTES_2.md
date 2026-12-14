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
| 1 | [Stage hashes as the entities define them; multi-active tables; kept hash columns](#1-stage-hashes-as-the-entities-define-them-multi-active-tables-kept-hash-columns) | In review | Fields on source tables, Satellite columns and reference table assignments (migration 0034); stage template refreshed (0035); copy for six import and two validation codes |

---

## 1. Stage hashes as the entities define them; multi-active tables; kept hash columns

**Status:** In review (branch `feat/dbt-import-stage-fidelity`). Background: spec D38–D45 in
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
