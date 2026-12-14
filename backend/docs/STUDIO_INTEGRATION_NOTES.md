# TurboVault Engine — Studio Integration Notes

The one handover document for the TurboVault Studio team: every change to the Engine's data model,
generation, import/export and issue codes that Studio may need to reflect in its UI. Each Engine pull
request that changes something Studio-relevant updates this file.

**Handed over.** Changes after item 36 are in [`STUDIO_INTEGRATION_NOTES_2.md`](STUDIO_INTEGRATION_NOTES_2.md).

**Status markers:** **Released** (in an Engine release) · **Merged** (on `main`, not yet released) ·
**In review** (open pull request) · **Planned** (decided, not implemented; field names may still change; the
section is completed when the Engine change lands). Items 1–3 were released in 0.24.0, items 4–29 in 0.25.0 (item 1 was reworked in 0.25.0).

| # | Change | Status | Studio work |
|---|--------|--------|-------------|
| 1 | [Pre-stages](#1-pre-stages) | Released 0.24.0 (PR #232), reworked in 0.25.0 (PR #238) | Show pre-stages (table type, columns) and map onto them; show the "generate into your dbt project" warning |
| 2 | [Snapshot control model names](#2-snapshot-control-model-names) | Released 0.24.0 (PR #232) | Template editor: new template variables |
| 3 | [Outdated stage template warning](#3-outdated-stage-template-warning) | Released 0.24.0 (PR #232) | Show the warning; keep Studio-stored stage templates current |
| 4 | [dbt project import](#4-dbt-project-import) | Released 0.25.0 (PR #238) | Upload artifacts, pass the project's settings, options, review the report |
| 5 | [Model names, paths and configs](#5-model-names-paths-and-configs) | Released 0.25.0 (PR #238) | Edit a generated model's name, folder, schema, materialization, tags, config; stage/pre-stage naming patterns |
| 6 | [Hash diff name and alias](#6-hash-diff-name-and-alias) | Released 0.25.0 (PR #238) | Two Satellite fields |
| 7 | [Stage options and missing columns](#7-stage-options-and-missing-columns) | Released 0.25.0 (PR #238) | Project defaults, source system and table overrides; flag a column as missing |
| 8 | [Derived columns that shadow a source column](#8-derived-columns-that-shadow-a-source-column) | Released 0.25.0 (PR #238) | Allow a derived column with a source column's name |
| 9 | [Satellite v1 options](#9-satellite-v1-options) | Released 0.25.0 (PR #238) | Satellite fields for its v1 view |
| 10 | [Hub, Link, PIT and snapshot control options; delivery method](#10-hub-link-pit-and-snapshot-control-options-delivery-method) | Released 0.25.0 (PR #238) | Fields on Hubs, Links, mappings, Satellites, source systems/tables, PITs and snapshot controls; two project settings |
| 11 | [Custom models](#11-custom-models) | Postponed | List, view and edit custom models |
| 12 | [Layer folders renumbered](#12-layer-folders-renumbered) | Released 0.25.0 (PR #238) | Use the new folder names wherever Studio shows or builds model paths |
| 13 | [JSON export and import of the new settings; snapshot controls](#13-json-export-and-import-of-the-new-settings-snapshot-controls) | Released 0.25.0 (PR #238) | Show the new `snapshot_control` plan entities; keep `generation_config` when Studio builds or edits exports |
| 14 | [Links select their dependent child keys](#14-links-select-their-dependent-child-keys) | Released 0.25.0 (PR #238) | Template editor: new variable `dependent_child_keys`; tell users their links gain columns |
| 15 | [Snapshot control logic as datavault4dbt reads it](#15-snapshot-control-logic-as-datavault4dbt-reads-it) | Released 0.25.0 (PR #238) | Offer the components datavault4dbt computes; show `SNAP_002`; template editor variables |
| 16 | [An imported dbt_project.yml comes back](#16-an-imported-dbt_projectyml-comes-back) | Released 0.25.0 (PR #238) | Store two new project settings and pass them to generation; reconcile with the manual dbt_project.yml |
| 17 | [Default tags setting](#17-default-tags-setting) | Released 0.25.0 (PR #238) | A project switch; the tag field of a model's settings now adds tags |
| 18 | [Folder structure; model folders setting; layers without schema](#18-folder-structure-model-folders-setting-layers-without-schema) | Released 0.25.0 (PR #238) | Folder pattern settings with placeholders; the model folders switch; "no custom schema" per layer |
| 19 | [Project settings a dbt project suggests; packages](#19-project-settings-a-dbt-project-suggests-packages) | Released 0.25.0 (PR #238) | Show the suggestions after a dry run, apply the accepted ones to the project's settings; store the packages |
| 20 | [Round trip: what a dbt import reads back; generation fixes](#20-round-trip-what-a-dbt-import-reads-back-generation-fixes) | Released 0.25.0 (PR #238) | None required; generated output changes in two places (stage hash key order, models without settings) |
| 21 | [Generating into an existing dbt project](#21-generating-into-an-existing-dbt-project) | Released 0.25.0 (PR #238) | Nothing for zip downloads; new generation options and issue codes; the record file in generated output |
| 22 | [Output attributes of #235, consolidated](#22-output-attributes-of-235-consolidated) | Released 0.25.0 (PR #238) | Code written against #235 (on `main`): use `ModelOutput` rows instead of the `generation_config` fields; `--standard-folders` instead of `--standard-paths`; the new template helpers |
| 23 | [Projects in the admin's dropdowns](#23-projects-in-the-admins-dropdowns) | Released 0.25.0 (PR #238) | None (Django admin only); Studio's own pickers should do the same |
| 24 | [Progress details](#24-progress-details) | Released 0.25.0 (PR #240) | Optional: a run log and real progress bars from `ProgressEvent.detail` |
| 25 | [Workbook prejoins and effectivity](#25-workbook-prejoins-and-effectivity) | Released 0.25.0 (PR #241) | Copy for `entity.imported_differently`; tell users that re-importing a workbook with link prejoins changes those links' hash keys |
| 26 | [Links without hubs; tables prejoined more than one way](#26-links-without-hubs-tables-prejoined-more-than-one-way) | Released 0.25.0 (PR #242) | Allow non-historized Links without Hubs and standard Links with one; copy for `validate.link.no_hashkey_input` and `validate.link.too_few_hubs`; prejoins identified by their join |
| 27 | [Previews of an entity's or a project's models and project files](#27-previews-of-an-entitys-or-a-projects-models-and-project-files) | Released 0.25.0 (PR #244) | Preview models and `dbt_project.yml` with Studio's settings and templates |
| 28 | [What only the dbt output applies](#28-what-only-the-dbt-output-applies) | Released 0.25.0 (PR #244) | Mark dbt-only fields and settings from `frameworks`; show `render.sqlmesh.settings_ignored` |
| 29 | [Every setting a dbt project tells, also the ones that match](#29-every-setting-a-dbt-project-tells-also-the-ones-that-match) | Released 0.25.0 (PR #245) | Show what the import found next to the project's settings, matching or not; read `current` and `source` instead of comparing yourself |
| 30 | [dbt import feedback: YAML with tabs, column types, tests, shared pre-stages](#30-dbt-import-feedback-yaml-with-tabs-column-types-tests-shared-pre-stages) | In review | The tests setting now works (template variable `generate_tests`); an action for another stage on a pre-stage |
| 31 | [Business Vault left out; groups below kind folders; source systems by name](#31-business-vault-left-out-groups-below-kind-folders-source-systems-by-name) | In review | Two dbt import options; source systems unique by name instead of by schema (Studio's checks, messages); copy for `dbt.models_left_out`; a minor Engine release (0.26.0) |
| 32 | [Link Hubs by relationships tests; Data Vault models without datavault4dbt; dispatch](#32-link-hubs-by-relationships-tests-data-vault-models-without-datavault4dbt-dispatch) | In review | A project setting (`datavault4dbt_dispatch`, a list); copy for `dbt.entity_not_datavault4dbt` and `dbt.macros_overridden` |
| 33 | [Generating into an existing dbt project: issue #248](#33-generating-into-an-existing-dbt-project-issue-248) | In review | Read file paths from `IssueLocation.paths`; drop the workarounds for record paths and selection runs |
| 34 | [Source tables without a stage; what a pre-stage reads](#34-source-tables-without-a-stage-what-a-pre-stage-reads) | In review | A per-table switch "Generate a stage"; show a pre-stage's sources and a source's pre-stages; copy for `dbt.sources_without_stage` and `validate.stage.not_generated`; a migration |
| 35 | [Model YAML switch; Hub sources without repeated keys; generate --on-error](#35-model-yaml-switch-hub-sources-without-repeated-keys-generate---on-error) | In review | A project setting per model kind and a field per model ("Generate YAML"); migrations 0032 and 0033 |
| 36 | [Non-ASCII letters in Data Vault names; length limit in bytes](#36-non-ascii-letters-in-data-vault-names-length-limit-in-bytes) | In review | Accept letters of any alphabet in Data Vault names (naming rule A, #451); copy for `entity.non_ascii_name` and `validate.name.non_ascii`; the length limit counts bytes and is an info |

Background for items 4–23, 27–28 and 30–32: [`07_dbt_project_import_specification.md`](07_dbt_project_import_specification.md).

---

## 1. Pre-stages

**Status:** Released in 0.24.0 (Engine PR #232), reworked in 0.25.0 (PR #238): pre-stages no longer store SQL. This section describes the reworked state; [Changes since PR #232](#changes-since-pr-232)
lists the differences. Engine docs: domain model §3.5, generation pipeline, validation rules, JSON import,
admin guide.

### What it is

Some data can't be loaded into the Raw Vault from its source table as it is: JSON to parse, a table to
pivot or unpivot, rows to deduplicate. The dbt project prepares such data in a model of its own, a
**pre-stage**, and TurboVault loads from that model. In the Engine a pre-stage is a **source table of type
`prestage`**. In every other respect it is a source table: it belongs to a source system, has columns, record
source and load date, derived columns and prejoins, and Hubs, Links and Satellites map its columns like any
table's.

**The model belongs to the dbt project and its developers, not to TurboVault.** TurboVault stores no SQL for
it and generates no file; the pre-stage only describes the model's output so the Raw Vault can be mapped onto
it. The generated stage reads the model with `ref()`, so the generated project works only inside the dbt
project that contains the model. (Decided after PR #232: TurboVault doesn't take responsibility for these
models, and SQLMesh or future output types couldn't run dbt models anyway.)

### Data model

| Model / field | Type | Default | Notes |
|---------------|------|---------|-------|
| `SourceTable.table_type` | choice: `physical`, `prestage` | `physical` | Labels: "Physical table", "Pre-stage". Property `is_prestage`. |
| `SourceTable.physical_table_name` | text | — | For a pre-stage: the name its model and stage are named after. Unique per source system, like any table. |
| `SourceColumn` (existing) | — | — | The model's **output columns** (name, data type, description). Needed for mapping. |

- Migration `0019_prestages` adds `table_type`; existing tables become `physical`.
- Migration `0022_prestages_maintained_in_dbt` removes `SourceTable.prestage_sql` and the `prestage` template
  entity type, and deletes workspace copies of the pre-stage templates (`ModelTemplate` rows with
  `entity_type = "prestage"`).
- A column's staging column (what mappings point to) is created by a `post_save` signal on
  `SourceColumn`. **Bulk inserts skip it**: save columns individually, or call
  `engine.services.staging_service.get_or_create_staging_column` for each.

### Generated dbt project

| File | Content |
|------|---------|
| `models/20_staging/<system>/stg__<system>__<table>.sql` | The stage reads the pre-stage with `source_model: 'pstg__<system>__<table>'` (dbt `ref()`). |
| `models/10_sources/source__<system>.yml` | Leaves pre-stages out. A system with only pre-stages gets no sources file. |
| `dbt_project.yml` | A `15_prestaging` block whenever the project has pre-stages: the staging layer's schema and materialization (`ephemeral` becomes `view`). The dbt project's models placed in `models/15_prestaging/` get these settings. |

Nothing is generated for the pre-stage itself. `<system>` and `<table>` are lowercased, spaces become `_`.
These are the default naming patterns: projects can change them (`stage_naming`, `prestage_naming`), and a
pre-stage or stage can store its own model name (item 5).

Behaviour to explain in the UI:

- **Generate into the dbt project.** The stage's `ref()` only resolves in the dbt project that contains the
  model; anywhere else dbt fails to compile it. Every dbt generation warns once per pre-stage.
- **Inputs keep their stages.** TurboVault doesn't know what the model reads, so every table gets its stage,
  including the tables only the model reads. (Until item 34: a table can now go without a stage, and a
  pre-stage records what it reads.)
- **Prejoins onto a pre-stage** read the model with `ref_model`.
- **Views or tables only.** datavault4dbt's stage reads its input's columns from the database, where an
  ephemeral model doesn't exist. The model's materialization is the dbt project's business; TurboVault no
  longer checks it.

### Issues to show

| Code | Severity | Meaning | Suggested UI |
|------|----------|---------|--------------|
| `render.prestage.maintained_in_dbt` | warning | dbt output only, once per pre-stage (`entity.type` `prestage`, `entity.name` the model name): the model belongs to the dbt project; generate into the dbt project that contains it. The message names the stage that reads it. When generating into an existing dbt project (item 21), only the pre-stages it lacks are reported. | Show prominently around generation, e.g. "This project needs N models from your dbt project", listing them |
| `render.sqlmesh.unsupported.prestage` | warning | SQLMesh output can't read the dbt model; it skips the pre-stage's stage | Note that pre-stages are dbt-only |
| `render.sqlmesh.prestage_dependent_skipped` | warning | SQLMesh output skipped a Hub, Link or Satellite loaded from a pre-stage's stage | List under the entity |
| `render.template_outdated` | warning | See item 3 | — |

The generation report has no artifacts with `entity_type: "prestage"`, and the dbt plan's `by_entity_type`
has no `prestage` entry. The single-file outputs (JSON, DBML) still count pre-stages as entities.

### Import and export

- **JSON export:** `sources[].tables[]` has `table_type` (`"physical"` | `"prestage"`). The export also
  carries the derived lists `prestages[]` (`model_name`, `table_name`, `source_system`, `description`,
  `columns`: the models the dbt project must contain), `stages[].prestage_model` and
  `stages[].prejoins[].target_model`. The import doesn't read these derived lists.
- **JSON import:**
  - Sets the table type.
  - An export from before pre-stages existed leaves table types unchanged.
  - A `prestage_sql` field (files exported while pre-stages had SQL) is ignored.
  - An unknown `table_type` fails with `source.invalid_json`.
  - Re-importing the same file changes nothing.
- **Excel, SQLite, IRiS, `source_metadata` imports** can't describe pre-stages. They leave them untouched,
  and `replace_all` keeps pre-stages and the source systems holding them.
- **IRiS export** keeps a pre-stage as a table, so its mappings stay valid.
- **dbt project import (item 4)** creates pre-stages for the project's own models that its stages read, and
  its report warns that the project must be generated back into that dbt project.
- **MCP `list_sources`** reports `table_type` per table.

### Suggested UI

- **Source table form:** a *Type* choice (Physical table / Pre-stage). For a pre-stage, show the model name
  the stage reads (`pstg__<system>__<table>`; editable with item 5) and a note that the model lives in the
  dbt project. No SQL editor.
- **Columns:** the model's output columns with data types. Mapping needs them; consider filling them from
  the warehouse or from the dbt project's `catalog.json` once the model exists.
- **Record source / load date:** usually a column the model passes through. A fixed record source naming
  the raw table (e.g. `!CRM.CUSTOMER_RAW`) keeps the original source in `rsrc`.
- **Table lists:** a type badge and a type filter.
- **Generation:** surface `render.prestage.maintained_in_dbt` before the user downloads or deploys the
  output. Generating a standalone project for a project with pre-stages gives a dbt project that doesn't
  compile until the models are added.

### Changes since PR #232

- Removed: `SourceTable.prestage_sql`, `SourceTable.clean()`'s SQL check, the `prestage` template entity type
  and the bundled pre-stage SQL and YAML templates. **Studio:** drop the SQL editor, the "maintained outside
  TurboVault" option and the pre-stage preview: every pre-stage is maintained in the dbt project.
- No pre-stage files are generated (they were `models/15_prestaging/<system>/pstg__….sql` and `.yml`). The
  `15_prestaging` block in `dbt_project.yml` is written whenever the project has pre-stages (was: when one has
  SQL).
- A table that only pre-stages read gets its stage again: without the SQL, TurboVault can't tell.
- Issue codes: `validate.prestage.ephemeral` and `validate.prestage.unknown_source` are gone;
  `render.prestage.maintained_in_dbt` is new.
- JSON export: `prestages[].sql` and `sources[].tables[].prestage_sql` are gone.
- The layer folders are renumbered (`10_sources`, `15_prestaging`, `20_staging`, …): see item 12.

### Related

- Item 5: a pre-stage stores its model's name as a `ModelOutput` of kind `prestage` (name
  only), so imported pre-stages keep their original names.

---

## 2. Snapshot control model names

**Status:** Released in 0.24.0, Engine PR #232 (fix).

A snapshot control stored with a `_v0` / `_v1` suffix (e.g. `control_snap_v0`) got YAML describing
`control_snap_v0_v0` / `control_snap_v0_v1`, matching no model, so its tests never ran. The model files were
named correctly.

- The `snapshot_control_v0` / `_v1` templates receive `name` = the **base name** (suffix stripped), plus
  `v0_name` and `v1_name` (the model names). The bundled templates use `v0_name` / `v1_name`.
- Stored template copies that still write `[[ name ]]_v0` now produce the right names too.
- **Studio:** if Studio shows template variables, add `v0_name` and `v1_name`. If Studio renders these
  templates itself, pass the same context.

---

## 3. Outdated stage template warning

**Status:** Released in 0.24.0, Engine PR #232.

Workspace copies of the templates (seeded by `workspace init`, stored as `ModelTemplate` rows) take
precedence over the bundled files. A stage template copied before pre-stages existed reads every table as a
dbt source; for a pre-stage, dbt would fail to find that source.

- When a rendered stage doesn't contain its pre-stage's model name (or a prejoined pre-stage's), generation
  reports `render.template_outdated` (warning) on the stage.
- **Studio:** show the warning. If Studio stores its own template copies, update them from the bundled
  `stage` template (it gained the `prestage_model` and `prejoin.target_model` branches).

---

## 4. dbt project import

**Status:** Released in 0.25.0 (Engine PR #238), spec Phases 2–5. It covers:

- the `DbtSource` in the import pipeline, with artifact detection and its issues, and the CLI;
- the mapping of stages, pre-stages (also from seeds, snapshots and other packages' models), Hubs, Links,
  Satellites, snapshot controls, PITs, reference tables and groups;
- the models' folders and settings, the project's `dbt_project.yml` and packages, and the suggested project
  settings (item 19);
- generating back into the dbt project (item 21), with a round trip test that runs in CI (item 20).

The user guide is `docs/02_getting-started/06_dbt-project-import.md`.

### API

```python
from engine.services.imports import DbtSource, ImportOptions, import_metadata

report = import_metadata(
    project=project,
    source=DbtSource(
        path=upload_dir / "manifest.json",      # or a dbt project folder
        catalog=upload_dir / "catalog.json",    # optional
        dbt_project=upload_dir / "dbt_project.yml",  # optional
        packages=upload_dir / "packages.yml",   # optional: or dependencies.yml / package-lock.yml
        import_descriptions=True,
        import_tags=True,
    ),
    options=ImportOptions(conflict_strategy="merge", dry_run=True),
    runtime_config=project_settings,  # EngineRuntimeConfig built from Studio's settings
)
```

- **`runtime_config` (new, all imports):** pass the project's settings, as for generation. Their naming patterns
  name the hash keys and hash diffs, and a dbt import stores a model's name only where it differs from what the
  patterns give (spec D22). Without it the Engine reads the project's `config.yml`, which Studio projects don't
  have, so the Engine's default patterns would apply.

- Files named `catalog.json`, `dbt_project.yml`, `packages.yml` beside an uploaded `manifest.json` are found
  without passing them (a manifest in `target/` also finds the project files one level up); explicit paths
  win.
- `IssueLocation` gained `node_id` (the dbt unique id, e.g. `model.shop.hub_customer`) and `parameter` (the
  macro parameter); `file` holds the model's file path.
- Parse-stage issues (codes in `engine/services/imports/codes.md`, "dbt project import"):
  `dbt.artifacts_located` (info: what was found), `dbt.catalog_missing` (warning), `dbt.project_file_missing`
  (warning), `dbt.packages_missing` (info), `dbt.resource_not_imported` (info, per resource type with its
  count), and the aborting errors `dbt.manifest_missing`, `dbt.unsupported_manifest_version`,
  `dbt.artifact_too_large`, `dbt.nothing_to_import` (a project mapping to no entity imports nothing; above all,
  `replace_all` can't empty a project).
- Mapping issues (same file, "Mapping the models"), each on a model's `node_id`, file and parameter:
  `dbt.model_render_failed`, `dbt.macro_unsupported`, `dbt.value_invalid`, `dbt.value_unresolved`,
  `dbt.parameter_ignored`, `dbt.parameter_given_twice`, `dbt.parameter_unsupported`,
  `dbt.reference_unresolved`, `dbt.link_hub_ambiguous`, `dbt.hash_inputs_differ`, `dbt.column_unknown`,
  `dbt.prestage_maintained_in_dbt`, `dbt.setting_suggested` (item 19), `dbt.model_not_mapped`, and
  `entity.depends_on_skipped` for entities left out because one they need is. Suggested grouping in the review
  step: errors (skipped models), warnings (imported differently), infos (models staying in the dbt project).
- Entities that can't be mapped are planned as `skip` with a reason (`missing_source_table`,
  `missing_reference`, `missing_parent`, `depends_on_skipped`, `invalid_configuration`); `replace_all` keeps the
  project's copy of them. With `error_strategy="fail_fast"`, any mapping error stops the import before anything
  is written.
- **What the mapping produces** (relevant for the review screen):
  - A stage reading a dbt source becomes that source table; its system is the dbt source (dbt sources sharing
    a schema become one system, with a warning). Record source and load date are set on the system when all its
    tables share them, and not stored at all when they equal what the project's defaults give.
  - A stage reading a model, seed or snapshot creates a pre-stage (table type `prestage`) whose stored
    `prestage` model name is that model. Several stages reading one model get one pre-stage each, all naming the
    same model.
  - Stage derived columns become derived columns of the table; Hub, Link and Satellite columns map to them, to
    prejoined columns or to source columns, matched by name.
  - Effectivity and record-tracking satellites set their Hub's or Link's flags and options.
  - Snapshot controls come with their logic rules (one per logic column and component), PITs and reference
    tables with their snapshot control and trigger column. The plan lists `snapshot_control` entities (item 13).
  - Groups come from TurboVault's folder structure and the models' tags (spec §7.6), else from the project's
    subject folders (`models/rdv/<subject>/`, item 19).
  - A model's name is stored as a `ModelOutput` only where it differs from the naming patterns; so are its
    folder and settings (materialization, schema, alias, tags, further config keys), only where they differ
    from what TurboVault generates (spec §9.1, as implemented).
- **Suggested project settings (new, `ImportReport.project_settings`, `ProjectSettings`):** the import reports,
  without applying them, the project settings the dbt project suggests: naming patterns, schemas, folders,
  defaults, its `dbt_project.yml` and packages. Shape, keys and flow: item 19.

Imports an existing datavault4dbt project from its dbt artifacts. The Engine never runs dbt or connects to the
warehouse.

- **Inputs:**
  - `manifest.json` (required, schema v12).
  - `catalog.json`, `dbt_project.yml`, `packages.yml` / `dependencies.yml` / `package-lock.yml`
    (optional).
  - Or a local dbt project folder (CLI and local use): the Engine finds the files in it and reports each as
    found or missing. A missing catalog or `dbt_project.yml` is a warning. Studio uploads the files.
  - Never `profiles.yml`.
- **Folder-level settings (spec D20):** with `dbt_project.yml` uploaded, each imported model keeps only the
  settings that differ from what its folder gives it in the generated project. That is the runtime config's
  `dbt_project_models` merged with TurboVault's layer settings. The dbt project's `models:` block is suggested
  as `dbt_project_models` (item 19). Applied before the import, it gives the models their folders' settings,
  and they store none of them. Not applied, each model stores the folder settings the generated project
  wouldn't give it (e.g. a schema that differs from TurboVault's), so it still comes back as it was. A block
  that only goes into a manual `dbt_project.yml` counts as not applied. Without `dbt_project.yml`, each model
  stores its effective settings.
- **Pre-stages:** the models upstream of the stages become pre-stages (item 1); their SQL stays in the dbt
  project. The report warns that the project must be generated back into that dbt project
  (`dbt.prestage_maintained_in_dbt`). Show this before the user confirms the import.
- **Options:** conflict strategy and dry run as for every import; import descriptions and tags (default on);
  keep unmapped models as custom models (item 11, default off).
- **Report:** per model imported / imported with changes / skipped, each issue with the model's node id,
  file path, parameter and a `dbt.*` code (spec §11). Also the naming patterns inferred, and counts of
  resources not imported (seeds, tests, …).
- **Suggested UI:**
  - An upload step (files or archive).
  - A dry-run review: entities to create or update, skipped models with reasons, warnings.
  - A confirm step.
  - Afterwards, the report linked from the import run.
- **Creating a project from a dbt project (the CLI's flow, for reference):** `turbovault project init
  --interactive` offers a dbt project next to the other sources. The flow:
  1. It shows the found and missing files, and asks about descriptions, tags, and whether the folder becomes
     the project's `dbt_project.path`.
  2. It creates the project. It doesn't create the default snapshot controls (the dbt project brings its
     own) and doesn't ask for schemas, naming patterns or materializations, since the suggestions cover them.
  3. It runs the suggested-settings flow of item 19, then imports.

  A Studio "new project from dbt" wizard can follow the same order. Engine-side nothing changes: it's the
  import as above, run on an empty project.

---

## 5. Model names, paths and configs

**Status:** Released in 0.25.0 (Engine PR #238). Engine docs: domain model §10, generation pipeline ("Model
names, folders and settings"), validation rules, project schema (naming patterns).

Every generated dbt model can keep its own name, folder, alias, schema, database, materialization, tags and
further `config()` keys. The dbt import (item 4) fills them from the original project; Studio users can edit
them. Empty means "as TurboVault derives it", and a project without stored values generates exactly as
before (verified byte for byte on the TPC-H sample).

**Preview of an entity's models:** `engine.services.generation.preview.generated_models(entity)` returns each dbt
model the entity generates: kind, model name, the `.sql` path generation writes, the stored fields (empty:
derived) and its `config()` block. It runs build, plan and render in memory (about 0.1 s for one entity of
the TPC-H sample), writes nothing and records no generation run. The Engine's admin shows it on each
entity's page; Studio can use it for a "generated models" panel next to the editable model outputs.

### Data model: `ModelOutput` (new table `model_output`, migration `0023_model_outputs`)

One row per entity and kind of model, only where something differs from the defaults.

| `kind` | Entity field | Name derived from (when `model_name` is empty) |
|--------|--------------|------------------------------------------------|
| `stage` | `source_table` | project pattern `stage_naming` (new) |
| `prestage` | `source_table` | project pattern `prestage_naming` (new); the name of the dbt project's model the stage reads |
| `hub` | `hub` | the hub's physical name (`model_name` not allowed) |
| `effectivity_satellite` | `hub` or `link` | `effectivity_satellite_naming` |
| `record_tracking_satellite` | `hub` or `link` | `record_tracking_satellite_naming` |
| `link` | `link` | the link's physical name (`model_name` not allowed) |
| `satellite_v0`, `satellite_v1` | `satellite` | `satellite_v0_naming`, `satellite_v1_naming` |
| `pit` | `pit` | the PIT's physical name (`model_name` not allowed) |
| `reference_table` | `reference_table` | its physical name (`model_name` not allowed) |
| `snapshot_control_v0`, `snapshot_control_v1` | `snapshot_control` | `<name>_v0`, `<name>_v1` |

| Field | Type | Notes |
|-------|------|-------|
| `project` | FK | Set from the entity on save; read-only in forms. |
| `kind` | choice | Labels: "Stage", "Pre-stage", "Hub", "Link", "Satellite (v0)", "Satellite (v1 view)", "Effectivity satellite", "Record-tracking satellite", "PIT", "Reference table", "Snapshot control table (v0)", "Snapshot control logic (v1)". |
| `framework` | choice | `dbt` (default; the only one so far). Another output, e.g. SQLMesh, gets rows of its own. A model is unique per entity, `framework` and `kind`. |
| `source_table` / `hub` / `link` / `satellite` / `pit` / `reference_table` / `snapshot_control` | FK, nullable | Exactly one is set (database check constraint `model_output_one_entity`); unique per entity and `kind`. |
| `model_name` | text, nullable | The model's (and file's) name. |
| `folder` | text, nullable | Relative to the dbt project, e.g. `models/raw_vault/hubs`; stored with `/` and without outer slashes. |
| `alias`, `schema_name`, `database_name`, `materialized` | text, nullable | `config(alias=…, schema=…, database=…, materialized=…)`. |
| `tags` | JSON list of strings, nullable | The model's own tags, **added** to TurboVault's default tags (spec D26; was "replace"). The project setting `add_default_tags` (item 17) turns the default tags off. |
| `config` | JSON object, nullable | Further `config()` keys written as they are, e.g. `unique_key`, `post_hook`, `on_schema_change`. Keys are identifiers, as a `config()` call takes them: `post_hook`, not `post-hook` (the dbt import converts). Not the keys that have their own field. |

`ModelOutput.clean()` messages (show them on the field):

- `kind`: "A Satellite (v0) model belongs to a satellite, not a hub." · "A pre-stage's model belongs to the dbt
  project: only its name is stored."
- `model_name`: "A Hub model is named by its physical name: rename the entity instead." · "'stg customer'
  can't name a dbt model: use letters, digits and underscores, without spaces, dots or slashes" · "Another
  model of the project is named 'x'."
- `folder`: "Folder '/models' must be relative to the dbt project" · "Folder '../x' must stay inside the dbt
  project (no '..' or '.')"
- `tags`: "Tags are a list of strings." · `config`: "Set 'schema' in its own field (schema_name), not in
  config." (also for `materialized`, `alias`, `database`, `tags`).

Helpers: `engine.models.model_output.model_name_error(name)`, `folder_error(folder)`,
`normalize_folder(folder)` return the same checks for live form validation.

### Generation

- **Names everywhere.** Every reference follows the resolved names: stages in hubs, links and satellites, a
  v0 table in its v1 view, satellites and the snapshot control in a PIT, v1 views in a reference table, a
  pre-stage in its stage. This also fixes custom `satellite_v0_naming`/`satellite_v1_naming` patterns, which
  the templates ignored before (they appended `_v0`/`_v1`).
- **Folders.** A model goes to its stored folder, else its layer folder. A satellite's v1 view without a
  folder follows its v0 table, effectivity and record-tracking satellites their parent, a snapshot control's
  v1 its v0. A model whose folder lies outside its layer's folder gets the layer's `materialized` and `schema`
  in its own `config()` (dbt_project.yml only configures the layer folders). A folder outside `models/` adds
  its top folder to `model-paths`.
- **`config()`.** Stored settings override the template defaults: `materialized`, `alias`, `schema`,
  `database`, `tags`, then the further keys. Example with `alias`, `schema_name`, `tags`, `config` stored:

  ```
  {{ config(
      alias='customer_hub',
      schema='raw',
      tags=['crm', 'core'],
      unique_key='hk_customer_h'
  ) }}
  ```
- **Option** `GenerationOptions.use_model_folders` (default `true`): `false` writes every model to its layer
  folder (names and settings stay). Suggested as a toggle "Use the stored folders" in the generate dialog.
- **New runtime config** (`EngineRuntimeConfig`, CLI `config.yml`): `stage_naming` (default
  `stg__[[ source_system ]]__[[ source_table ]]`) and `prestage_naming` (default
  `pstg__[[ source_system ]]__[[ source_table ]]`). `[[ source_system ]]` is the source system's dbt name
  (lowercase, spaces as `_`), `[[ source_table ]]` the physical table name in lowercase.
- **Export (JSON):** definitions carry the resolved models (derived, not read back by the JSON import):
  `stages[].output`, `hubs[].output` / `effectivity_satellite_output` / `record_tracking_satellite_output`,
  `links[].output` / `record_tracking_satellite_output`, `satellites[].v0_output` / `v1_output`,
  `pits[].output` and `satellite_models`, `reference_tables[].output` and `satellites[].model_name`,
  `snapshot_controls[].v0_output` / `v1_output`. Each output: `model_name`, `folder`, `alias`, `schema_name`,
  `database_name`, `materialized`, `tags`, `config`. (Round-tripping the stored rows through the JSON format
  comes with the dbt import's domain model, Phase 4.)

### Templates

- SQL templates write the block with `[[ model_config(materialized=materialization, tags=[...]) ]]`, YAML
  templates the tags with `[[ model_tags([...]) ]]`. The bundled `satellite_v1` templates use `v0_name` /
  `v1_name`, `pit` uses `satellite_models`, `reference_table` uses `sat.model_name`.
- `model_config` and `model_tags` are also globals of the template environment that write the defaults, so
  rendering a template outside generation still works.
- **Model preview (entity detail pages).** The preview must show what generation writes. Preferred: run the
  pipeline for the entity, `generate(project=…, output_type="dbt", output_path=None,
  options=GenerationOptions(dry_run=True, return_content=True, entity_selection=EntitySelection(…)))`, and
  show the artifacts' `content`: stored names, folders (`path`), `config()` settings and every reference are
  applied. If Studio renders the templates itself instead, it must pass the model's context,
  `**ModelConfig(output, layer).context()` from `engine.services.generation.model_config` (with the
  entity's output from the export, e.g. `HubDefinition.output`), plus `v0_name`/`v1_name` for v1 views; else
  the preview shows the defaults while generation writes the stored settings.
- Workspace copies of the templates made before this change keep working while nothing is stored. When a
  model has stored settings or names they ignore, generation reports `render.template_outdated` (warning)
  on the model. **Studio:** if Studio keeps its own template copies, update them from the bundled ones.

### Issues to show

| Code | Severity | Meaning | Suggested UI |
|------|----------|---------|--------------|
| `validate.model.duplicate_name` | error | Two models share a name (case-insensitive; pre-stages count). The message names both entities. | Show on the model name field |
| `validate.model.invalid_name` | error | A name would leave the project folder (slashes, `..`); nothing is written for it | Show on the name |
| `validate.model.invalid_folder` | error | A folder leaves the project; nothing is written for it | Show on the folder field |
| `render.template_outdated` | warning | See above and item 3 | Link to the template editor |

### Suggested UI

- A "dbt models" section on the source table, Hub, Link, Satellite, PIT, reference table and snapshot control
  forms: one row per kind of model the entity has, showing the resolved name (placeholder: the derived one)
  and editable name, folder, alias, schema, database, materialization, tags and extra config (key/value).
- Project settings: naming pattern fields for stages and pre-stages, with a preview of a resulting name.
- A pre-stage shows only the model name.
- The Django admin of the Engine has the same inlines, for reference.

---

## 6. Hash diff name and alias

**Status:** Released in 0.25.0 (Engine PR #238), migration `0024_satellite_and_stage_options`. Engine docs:
domain model §7.1.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `Satellite.hashdiff_name` | text, nullable | empty | The stage's hash diff column. Empty: the project's `hashdiff_naming` pattern (placeholder: the derived name, e.g. `hd_CUSTOMER_S`). |
| `Satellite.hashdiff_alias` | text, nullable | empty | The column's name inside the Satellite when it differs, e.g. a uniform `hashdiff` in every Satellite. |

- Generation: the stage's `hashed_columns` uses the name; the v0 model writes
  `src_hashdiff: {source_column: <name>, alias: <alias>}` when an alias is set; the v1 view reads the alias.
- `Satellite.clean()`: a non-historized Satellite can't have either ("A non-historized satellite has no hash
  diff: clear the hash diff name and alias.").
- New issue `validate.stage.duplicate_hashdiff` (error): two Satellites of one stage share a hash diff name
  but hash different columns. Show on the hash diff name.
- **Studio:** two optional fields on the Satellite form (hidden for non-historized Satellites).

---

## 7. Stage options and missing columns

**Status:** Released in 0.25.0 (Engine PR #238), migration `0024_satellite_and_stage_options`. Engine docs:
domain model §3.1–3.3, project schema.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `EngineRuntimeConfig.include_source_columns` / CLI `configuration.include_source_columns` | bool | `true` | Project default. |
| `EngineRuntimeConfig.enable_ghost_records` / CLI `configuration.enable_ghost_records` | bool | `true` | Project default. |
| `SourceSystem.include_source_columns`, `SourceSystem.enable_ghost_records` | bool, nullable | empty | Empty: the project's. |
| `SourceTable.include_source_columns`, `SourceTable.enable_ghost_records` | bool, nullable | empty | Empty: the system's, then the project's. |
| `SourceTable.sequence_column` | text, nullable | empty | datavault4dbt `sequence`. |
| `SourceColumn.is_missing` | bool | `false` | The source no longer has the column. |

- Generation writes an option only where it differs from datavault4dbt's default (`true`), so nothing changes
  for projects that set nothing. A missing column goes to the stage's `missing_columns` (name: data type) and
  stays mappable; `sources.yml` leaves it out.
- **Studio:** project settings for the two defaults; tri-state controls (inherit / on / off) on the source
  system and source table forms, plus the sequence column; a "missing in source" toggle on columns, which
  keeps the column's data type editable (the stage needs it).

---

## 8. Derived columns that shadow a source column

**Status:** Released in 0.25.0 (Engine PR #238). Breaking change to derived columns.

- A derived column may take the name of a source column of its table (case-insensitive): it **shadows** it.
  datavault4dbt's stage replaces the source column with the derived value. Property
  `DerivedColumn.shadowed_column` returns the source column it replaces.
- `DerivedColumn.clean()` now only rejects a prejoined column's name ("'X' is a column a prejoin brings into
  CUSTOMER's stage.").
- Everything that maps the shadowed source column reads the derived value. A Hub or Link transformation of it
  builds on the derived value (`UPPER((TRIM(C_NAME)))`) instead of conflicting (planned validation dropped).
- JSON import: a table may list a source column and a derived column of the same name; both are created.
- **Studio:** drop the client-side "name already used" check for source columns (keep it for prejoined
  columns); in column pickers, show a shadowed source column as "replaced by derived column"; a mapping of
  either reads the derived value.

---

## 9. Satellite v1 options

**Status:** Released in 0.25.0 (Engine PR #238), migration `0024_satellite_and_stage_options`. Engine docs:
domain model §7.1.

| Field | Type | Default | Notes |
|-------|------|---------|-------|
| `Satellite.create_v1_view` | bool, nullable | empty | Whether the Satellite gets a v1 view. Empty: the project's `generate_satellite_v1_views` (generation option). Standard, multi-active and reference Satellites only. |
| `Satellite.v1_ledts_alias` | text, nullable | empty | The view's load end date column. Empty: datavault4dbt's `ledts_alias` variable. |
| `Satellite.v1_add_is_current_flag` | bool | `true` | As always generated. |
| `Satellite.v1_include_payload` | bool | `true` | Standard Satellites only. |

- New export helper `SatelliteDefinition.gets_v1_view(project_default)`; the plan, validation and SQLMesh output
  use it too (the plan now also counts the v1 views of reference Satellites, which it missed before).
- New issue `validate.reference_table.satellite_without_v1` (warning): a reference table reads a Satellite
  without a v1 view.
- **Studio:** a "v1 view" section on the Satellite form (tri-state "v1 view: project default / on / off").

---

## 10. Hub, Link, PIT and snapshot control options; delivery method

**Status:** Released in 0.25.0 (Engine PR #238), migration `0025_hub_link_pit_snapshot_options`. Engine docs:
domain model §3.1–3.2 (delivery method), §4.1, §4.3, §5.1, §8.1, §8.3, §9.1; project schema.

### New fields

| Model / field | Type | Default | Notes |
|---------------|------|---------|-------|
| `Hub.disable_hwm`, `Link.disable_hwm`, `Satellite.disable_hwm` | bool | `false` | Load without the high-water mark (every run reads all of the stage). Not for non-historized Satellites. |
| `Hub.effectivity_is_active_alias`, `Link.effectivity_is_active_alias` | text, nullable | empty | Name of the effectivity Satellite's `is_active` column. |
| `Hub.effectivity_disable_hwm`, `Link.effectivity_disable_hwm` | bool | `false` | For the effectivity Satellite. |
| `Hub.effectivity_additional_columns`, `Link.effectivity_additional_columns` | JSON list, nullable | empty | Further stage columns the effectivity Satellite carries. |
| `Link.create_effectivity_satellite` | bool | `false` | **New: effectivity Satellites on Links.** Tracks the Link's hash key in its first source's stage; named by `effectivity_satellite_naming` (`order_customer_es`); `ModelOutput` kind `effectivity_satellite` now also on Links. |
| `Link.union_strategy` | choice `all` / `distinct`, nullable | empty | Non-historized Links only (datavault4dbt default `all`). |
| `HubSourceMapping.stage_hashkey_name` | text, nullable | empty | **Role-playing:** the stage's hash key this mapping loads, when it isn't the Hub's. Mappings of one table with different hash keys become separate sources of the Hub (`source_models` entries with `hk_column`); the stage computes each hash key. Example: the user Hub loaded from a commits stage twice, as `hk_author_h` (author_id) and `hk_committer_h` (committer_id). |
| `SourceSystem.delivery_method`, `SourceTable.delivery_method` | choice `single_batch` / `multi_batch`, nullable | empty | Inherits table → system → project. See below. |
| `PIT.use_snapshot_optimization` | **now nullable** | empty (was `true`) | Written only when set (datavault4dbt `snapshot_optimization`, default off). **Migration 0023 empties all existing values**: they were never written, so generation stays the same. |
| `PIT.custom_record_source` | text | — | Existing field, **now written** as `custom_rsrc`. |
| `SnapshotControlTable.snapshot_end_date` | **now nullable** | empty (was end of current year + 5) | Empty: the snapshot range runs up to the current date (datavault4dbt's default). When set, written as `end_date`: the snapshot table then holds dates up to that day, including future ones. **Migration 0023 empties all existing values**: they were never written, and writing the old default would add five years of future snapshots to every PIT. New snapshot controls (CLI defaults, import defaults) get none. |
| `SnapshotControlTable.sdts_alias` | text, nullable | empty | Name of the snapshot date column. |

### Generation changes

- Hub and Link **additional columns** (`HubColumn` / `LinkColumn` of type `additional_column`, which existed
  but were never generated) are now written as `additional_columns`. The stage provides them under the
  column's name: a mapping from a differently named stage column becomes a renaming derived column.
  datavault4dbt needs each additional column in every source stage of the Hub/Link.
- **Snapshot-based reference tables** were generated as `historized: 'latest'` (a bug); they now write
  `historized: 'snapshot'`, `snapshot_relation` (the snapshot control's v1 model) and
  `snapshot_trigger_column` (the logic column).
- Everything else is written only when set; projects that set nothing generate exactly as before.

### Delivery method (issue #468)

| Setting | Where | Default |
|---------|-------|---------|
| `use_delivery_method` | `EngineRuntimeConfig` / CLI `configuration` | `false` |
| `delivery_method` | `EngineRuntimeConfig` / CLI `configuration` (project default) | `multi_batch` |
| `delivery_method` | source system, source table | inherit |

With the switch on, models loading only single-batch data write `source_is_single_batch: true`: standard,
multi-active, non-historized and reference Satellites (from their stage), non-historized Links (only when every
source stage is single-batch), effectivity Satellites (from the stage they read; they always write the
parameter, `false` otherwise). With the switch off nothing changes.

### Suggested UI

- Hub/Link forms: "Loading" section (`disable_hwm`; Links: union strategy for non-historized Links) and an
  "Effectivity satellite" section (create, `is_active` column name, high-water mark, additional columns).
- Hub source mappings: an optional "stage hash key" per mapping, shown as a role ("loads the Hub as
  hk_author_h").
- Satellite form: `disable_hwm` (hidden for non-historized).
- Source system/table forms: delivery method (inherit / single batch / multi batch); project settings: the
  switch and the default.
- PIT form: snapshot optimization as tri-state (default / on / off); custom record source.
- Snapshot control form: optional end date ("empty: up to today"), snapshot date column name.

---

## 11. Custom models

**Status:** Postponed (spec D19): not part of the dbt import pull request. Optional on import.

Models the import can't map (Business Vault, marts, …), kept with their SQL, YAML properties and output
attributes, and written back unchanged. Generation warns when a custom model refers to a model that no longer
exists. SQLMesh output skips them. **Studio:** list, view and edit custom models (SQL editor, properties,
output attributes); show broken references.

---

## 12. Layer folders renumbered

**Status:** Released in 0.25.0 (Engine PR #238). Breaking change.

Generated dbt projects number their layer folders in tens, leaving room for layers in between:

| Layer | Before | Now |
|-------|--------|-----|
| Control (snapshot controls) | `models/00_control` | `models/00_control` |
| Sources | `models/01_sources` | `models/10_sources` |
| Pre-staging (the dbt project's own pre-stage models) | `models/01_prestaging` | `models/15_prestaging` |
| Staging | `models/02_staging` | `models/20_staging` |
| Raw Vault | `models/03_raw_vault` | `models/30_raw_vault` |
| Business Vault | `models/04_business_vault` | `models/40_business_vault` |

- `dbt_project.yml` configures the new folder names. SQLMesh output is unchanged.
- Projects that keep their own `dbt_project.yml`, or select models by path (`dbt run -s path:models/03_raw_vault`),
  must switch to the new names.
- The bundled `dbt_project.yml` template renders the new keys. Its `15_prestaging` block appears when the
  `prestaging_materialization` variable is set: the Engine sets it to the staging materialization (`view` for
  `ephemeral`) when the project has pre-stages.
- **Studio:** use the new names wherever Studio shows, filters or links generated paths (file tree, previews,
  its `dbt_project.yml` prefill). Consider telling existing users once, since their path selectors break.

---

## 13. JSON export and import of the new settings; snapshot controls

**Status:** Released in 0.25.0 (Engine PR #238). Engine docs: JSON import ("Options and settings", "Model
settings", "Snapshot controls").

A JSON export now restores everything items 5–10 added, and its snapshot controls. Exporting a project and
importing the file into an empty project gives the same stored values; importing it into the project itself
changes nothing.

### Export format

- **`generation_config`** (new; the format of issue #442 and #235) on source tables, hubs, links, satellites,
  PITs, reference tables and snapshot controls: the stored settings of the entity's models, keyed by framework
  (`dbt`) and kind (`stage`, `hub`, `satellite_v1`, ...). Each kind holds any of `model_name`, `file_path`,
  `alias`, `schema`, `database`, `materialized`, `tags`, `custom_config_json`; unset ones are left out, and so
  are kinds without stored values, so most entities have `{}`. Mapping onto `ModelOutput`:
  - `file_path`: the model's `.sql` file relative to `models/` (`raw_vault/hubs/hub_customer.sql`), i.e. the
    `folder` without `models/` plus the model's name. A folder outside `models/` (another dbt model path) can't
    be written this way and is left out of the export (logged).
  - `schema` / `database` / `custom_config_json`: `schema_name` / `database_name` / `config`.
  - `tags`: the model's own tags, added to the default ones (not #235's "replace").
- The resolved models (`output`, `v0_output`, `v1_output`, `effectivity_satellite_output`, ...) stay as they
  are. They are what generation uses and are not read back.

### Import rules

- A field the file has is restored, an empty value included: `"sequence_column": null` clears the table's
  sequence column, `"create_v1_view": null` makes the satellite follow the project's setting. A field the file
  doesn't have (an export from an older Engine) leaves the project's value alone. This covers the stage
  options and delivery method of systems and tables, `is_missing`, the hub source's `hk_column` (stored as the
  mapping's `stage_hashkey_name`), the hub/link/satellite high-water mark and effectivity options, the link's
  `union_strategy`, the satellite's hash diff alias and v1 options, the PIT's `use_snapshot_optimization` and
  `include_business_objects_before_appearance`, and the snapshot control's `sdts_alias` and end date.
- An entity gets exactly the `generation_config` the file lists: a kind the file leaves out is removed; a file
  without the key (an older export) leaves the stored outputs alone. A `file_path`'s file name is stored as
  `model_name` only where it isn't the name TurboVault derives (`model_name` wins), so a round trip stores
  nothing new. A stored setting that fails `ModelOutput.clean()` (e.g. a name another model has) is reported as
  `entity.invalid_configuration`, with the `clean()` message, and not stored; the entity is still imported. A
  value that breaks the format's rules (a `file_path` leaving `models/`, a config key that isn't an identifier)
  makes the file invalid (`source.invalid_json`).
- `hashdiff_name` in the export is the generated hash diff column. The import stores it on the satellite only
  where it differs from the importing project's `hashdiff_naming` pattern.
- The PIT's `custom_record_source` is now read (a JSON import used to clear it).

### Snapshot controls

- Before, a JSON import never stored the export's snapshot controls (PITs got a new control with default
  dates instead). Now they are created and updated, with dates, daily time, `sdts_alias`, logic patterns and
  model outputs (`generation_config`), before the reference tables and PITs.
- Matched by base name: `control_snap`, `control_snap_v0` and `control_snap_v1` are one control; an existing
  control keeps its name. Logic patterns are added and updated, never removed. Snapshot controls are never
  deleted, not even by `replace_all`, since PITs and reference tables may read them.
- PITs and reference tables find their control by its v1 model name, also when a stored model name renamed it.
  Snapshot-based reference tables now get their snapshot control and logic set on import (they had none).
- **Plan:** a new entity type `snapshot_control` (`create`, `update`, `unchanged`, or `skip` with
  `skip_snapshots` / `update_only`). Change paths: the control's own fields (`snapshot_start_date`,
  `snapshot_end_date`, `daily_snapshot_time`, `sdts_alias`), `logic_rules.<column>` (added) and
  `logic_rules.<column>.<field>` (changed).
- Change paths for model outputs on every entity: `model_outputs.<kind>` (added or removed) and
  `model_outputs.<kind>.<field>` (changed).
- `project init` from a JSON export creates no default snapshot controls and now imports the export's
  controls and PITs. Before, it ran the import with `skip_snapshots`, which left every PIT out.

### Studio

- If Studio shows the import plan by entity type, add `snapshot_control` ("Snapshot control").
- If Studio builds or edits JSON exports itself, carry `generation_config` through unchanged.

---

## 14. Links select their dependent child keys

**Status:** Released in 0.25.0 (Engine PR #238). Spec D23. Changes generated output.

datavault4dbt has no dependent child key concept: a link lists such keys in `foreign_hashkeys` after the hub
hash keys, as plain columns, and the link hash key hashes them. TurboVault hashed a link's dependent child keys
into the link hash key but didn't select them, so the link table lacked the columns.

- Generated standard links (`link`) now write each dependent child key into `foreign_hashkeys` after the hub
  hash keys. Non-historized links (`nh_link`) write them first in their `payload`, which datavault4dbt
  requires and selects as the link's own columns (after the load date and record source). The YAML describes
  each one ("Dependent child key" unless the column has a description). The link hash key is unchanged.
- A non-historized link with neither payload columns nor dependent child keys fails validation with
  `validate.link.nh_without_payload`: datavault4dbt can't build it.
- A dependent child key named differently from its stage column (e.g. link column `DCK_COMMENT` mapped from
  `O_COMMENT`) gets a renaming derived column in the stage, so the link can select it by its name.
- The export's `LinkDefinition` gained `dependent_child_keys` (names, in order); `foreign_hashkeys` still holds
  the hub hash keys only (the SQLMesh output is unchanged).
- A workspace's copy of a link template from before this change doesn't write them: generation warns with
  `TPL_003` for links that have dependent child keys.
- **Studio:** if the template editor lists variables, add `dependent_child_keys`. Projects with dependent child
  keys get new link columns on their next generation (the TPC-H sample: `LINEITEM_NL`, `ORDERS_CUSTOMERS_L`);
  incremental links need a full refresh or a schema change to add them.

---

## 15. Snapshot control logic as datavault4dbt reads it

**Status:** Released in 0.25.0 (Engine PR #238). Spec D24. Changes generated output; fixes snapshot controls that
datavault4dbt partly ignored.

datavault4dbt's `control_snap_v1` reads `log_logic` intervals: `daily`, `weekly`, `monthly`, `yearly` (computed
from the snapshot's day and the beginning of its week, month and year). TurboVault wrote its component names
(`beginning_of_month`, `end_of_week`, ...) as keys, which datavault4dbt ignores: only `daily` took effect, and a
control without a daily rule produced an invalid model.

- **Generation:** `daily` → `daily`, `beginning_of_week` → `weekly`, `beginning_of_month` → `monthly`,
  `beginning_of_year` → `yearly`. Logic rules are grouped by their column name: one column named like the
  `datavault4dbt.snapshot_trigger_column` variable (default `is_active`) is written as a mapping, several columns
  as a list of `{column: {...}}` entries (datavault4dbt 1.18 reads lists, 1.0 doesn't). The v1 model's YAML
  lists each logic column once and names the snapshot date column after `sdts_alias`.
- **Components without an interval** (end of week, month, year; beginning and end of quarter) and a second rule
  with the same interval in one column are left out with the generation warning `SNAP_002` (entity type
  `snapshot_control`, the control's name).
- A workspace copy of the `snapshot_control_v1` template that still writes component names gets `TPL_003`.
  New template variables: `log_logic_columns` (list of `{name, intervals: [{name, duration, unit, forever}]}`)
  and `log_logic_mapping` (bool).
- **Default snapshot control** (new projects, and the import's fallback for PITs): one `is_active` column with
  daily snapshots for 3 months, weekly for 1 year, monthly for 5 years and yearly forever. It was five columns
  (`snap_daily` ... `snap_yearly`) of end-of-period components. Stored controls aren't changed.
- **Studio:** in the logic editor, offer (or mark as generated) only `daily`, beginning of week, beginning of
  month and beginning of year, at most once per column; explain that rules sharing a column name form one logic
  column, and that PITs pick a column by its name (`snapshot_trigger_column`). Show `SNAP_002` warnings.

---

## 16. An imported dbt_project.yml comes back

**Status:** Released in 0.25.0 (Engine PR #238). Spec D20, D25. The import reports the settings in
`ImportReport.project_settings` (item 4); the CLI writes them into `config.yml` on request.

A project imported from a dbt project keeps that project's `dbt_project.yml`, and generation writes it back, so
the generated file matches the original in content (comments and formatting aside).

- **Runtime config (`EngineRuntimeConfig`), new fields:**
  - `dbt_project_models: dict` — the project's `models:` block without the project-name level (folder-level
    `+materialized`, `+schema`, `+tags`, hooks, nested folders).
  - `dbt_project_settings: dict` — every other top-level setting: `version`, the paths, `clean-targets`,
    `require-dbt-version`, `seeds:`, `snapshots:`, `on-run-start`/`on-run-end`, `dispatch`, `quoting`, other
    packages' `models:` entries (under `models`), ...
  - The imported project's `name`, `profile` and `vars` go to the existing `dbt_project_name`, `profile_name`
    and `global_vars`.
- **Generation:** `version`, paths and `clean-targets` replace the defaults; TurboVault's model paths are added to
  the imported `model-paths`; the `models:` block is the imported one with TurboVault's layer folders merged in
  (their `+schema`/`+materialized` win for those folders); other settings follow as they are. Without these
  fields, `dbt_project.yml` is unchanged.
- **Template:** `dbt_project.yml.j2` gained the variables `project_version`, `analysis_paths`, `test_paths`,
  `seed_paths`, `macro_paths`, `snapshot_paths`, `clean_targets`, `models_block` and `extra_block` (all
  optional; Studio's prefill rendering with the old variables still works). A workspace copy that doesn't write
  the imported settings gets `TPL_003`.
- **CLI:** `config.yml` keeps them under `dbt_project:` (`vars`, `models`, `settings`, and `packages`, item 19);
  `dbt_project.path` is now optional.
- **Studio:** store the two new settings with the project and pass them in the runtime config. Studio's manual
  `dbt_project.yml` overrides the generated file anyway; when a project has imported settings, consider
  prefilling the manual file from a generation with them, or showing them read-only.

---

## 17. Default tags setting

**Status:** Released in 0.25.0 (Engine PR #238). Spec D26.

- **New project setting `add_default_tags`** (runtime config, `config.yml` `configuration.add_default_tags`),
  default `true`: generated models carry TurboVault's default tags (`hub`, `raw_vault`, the group, ...). Off:
  they carry only their own tags (`ModelOutput.tags`), and a model without any has no tags.
- **`ModelOutput.tags` now adds** to the default tags instead of replacing them. A single model can no longer drop
  the default tags; the setting turns them off for every model. An empty list means the same as null.
- **dbt imports** store only the tags a model has beyond its folder's (imported `dbt_project.yml`) and, with the
  setting on, TurboVault's defaults. The import suggests turning the setting off (item 4, suggested project
  settings), so an imported project keeps exactly its models' tags; users can turn it on later.
- Workspace template copies that write fixed tags get `TPL_003` while the setting is off.
- **Studio:** a switch in the project settings ("Add TurboVault's default tags"); the tag field of a model's
  settings reads "Additional tags".

---

## 18. Folder structure; model folders setting; layers without schema

**Status:** Released in 0.25.0 (Engine PR #238). Spec D27. The defaults generate exactly the files they did.

### Folder patterns (new project setting)

- **Runtime config `folders: dict[str, str]`** (`config.yml` `configuration.folders`): a folder pattern per layer
  (`control`, `sources`, `prestaging`, `staging`, `raw_vault`, `business_vault`) and, optionally, per kind of
  model (`stage`, `hub`, `link`, `satellite`, `satellite_v1`, `effectivity_satellite`,
  `record_tracking_satellite`, `reference_table`, `pit`, `snapshot_control`). Unset keys keep TurboVault's layout:
  `models/00_control`, `models/10_sources`, `models/15_prestaging`, `models/20_staging/[[ source_system ]]`,
  `models/30_raw_vault/[[ group ]]`, `models/40_business_vault`, and `models/40_business_vault/pits/[[ group ]]`
  for PITs. A kind without a pattern uses its layer's; v1 views, effectivity and record-tracking satellites
  follow their v0 or parent unless they have their own.
- **Placeholders:** `[[ group ]]` (lowercase, spaces/dashes as `_`), `[[ group_name ]]` (as named),
  `[[ source_system ]]`, `[[ source_system_name ]]`. A folder whose placeholder has no value is left out (no
  group: the layer's folder). The source system is a stage's table's. For other models it comes from the
  tables they load (a hub's primary source tables, a link's source tables, a satellite's table); PITs, reference
  tables, effectivity and record-tracking satellites take their hub's or link's. Several systems: the most common
  one, then the first by name (`folder_config.main_source_system`). Only the default stage pattern uses it.
- **Validation** (`engine.services.generation.folder_config.folder_pattern_error(pattern)`, and
  `FOLDER_KEYS`): known keys and placeholders, relative, no `..`, at least a model path and a folder. Messages:
  "Unknown folders: ...", "Folder pattern '...' uses unknown placeholders: ...", "... must be relative to the
  dbt project", "... must stay inside the dbt project", "... needs a model path and a folder (e.g.
  models/raw_vault)".
- **Generation:** `dbt_project.yml` configures each layer on its pattern's fixed part (nested keys for deeper
  folders), `model-paths` gains the patterns' top folders, and a model outside its layer's folder (or in one two
  layers share) carries its layer's settings in `config()`. Entity previews (Studio's model preview) aren't
  affected: they render the SQL/YAML only.
- **Studio:** a "Folder structure" section in the project settings: one input per layer with the default as
  placeholder text, and an "advanced" list for per-kind patterns; show the placeholders and validate live.

### Model folders (new project setting)

- **Runtime config `use_model_folders: bool`** (default `true`; `config.yml` `configuration.use_model_folders`):
  models with a stored folder (`ModelOutput.folder`, e.g. from a dbt import) go there. Off: every model goes to
  its folder pattern (TurboVault's structure) and keeps the settings its original folder gave it through an
  imported `dbt_project.yml` (written into its `config()` where they differ); `dbt_project.yml` then keeps only
  the imported settings for every model, not the imported folders'.
- `GenerationOptions.use_model_folders` is now `bool | None` (None: the project's setting; it was `True`).
- **Studio:** a switch "Use the models' own folders" (on by default), worth showing for imported projects.

### Layers without a custom schema

- `stage_schema`, `rdv_schema`, `bdv_schema`, `control_schema` may be **null** (runtime config `None`): no
  `+schema` for that layer, so its models build into the target's schema (dbt projects without custom schemas).
  An empty string still means TurboVault's default name. SQLMesh output uses the layer's name for such a layer.
- **Studio:** a "No custom schema" option per layer schema.

---

## 19. Project settings a dbt project suggests; packages

**Status:** Released in 0.25.0 (Engine PR #238). Spec D22, D28 (§8, §8.1). Replaces the first shape of
`ProjectSettings` on this branch (`naming`, `dbt_project_name`, ... fields): never released.

A dbt import infers the settings most of the project's models follow and copies the dbt project's own files. It
applies nothing: it suggests what differs from the project's settings, and stores on each entity only what
differs from the settings it was given.

### Report

- **`ImportReport.project_settings: ProjectSettings | None`** with `suggestions: dict[str, SettingSuggestion]`,
  keyed by `EngineRuntimeConfig` field; a dotted key sets one entry of a mapping field
  (`folders.raw_vault`, `model_materializations.pit`). `SettingSuggestion`: `value` (the field's value, may be
  `null`: e.g. `rdv_schema: null`, no custom schema), `matching` and `total` (how many models, names, tables or
  stages follow it; both `null` for a value copied from the dbt project's files), `current` and `source`
  (item 29). `ProjectSettings.found` lists every setting the import tells, the matching ones too (item 29).
- **Keys:** `hashkey_naming`, `hashdiff_naming`, `satellite_v0_naming`, `satellite_v1_naming`,
  `effectivity_satellite_naming`, `record_tracking_satellite_naming`, `stage_naming`, `prestage_naming`;
  `stage_schema`, `rdv_schema`, `bdv_schema`, `control_schema`; `staging_materialization`,
  `raw_vault_materialization`, `business_vault_materialization`, `control_materialization`,
  `model_materializations.<kind>`; `default_record_source_value`, `default_load_date_value`,
  `default_static_part_of_record_source`; `include_source_columns`, `enable_ghost_records`;
  `use_delivery_method`, `delivery_method`; `add_default_tags`; `folders.<layer or kind>` (item 18); copied:
  `dbt_project_name`, `profile_name`, `global_vars`, `dbt_project_models`, `dbt_project_settings` (item 16) and
  `dbt_packages` (below).
- **Issue:** one `dbt.setting_suggested` info per suggestion ("The dbt project suggests rdv_schema: 'edw' (5 of
  5 models follow it); the project's is 'rdv'"). Replaces `dbt.naming_inferred` and `dbt.project_setting`.
- **Applying:** `EngineRuntimeConfig.with_settings(values)` returns a copy with `{key: value}` applied (dotted
  keys too; an unknown key raises `ValueError`). The CLI writes them into `config.yml` with
  `engine.services.project_config.apply_settings(path, values)` (keeps everything else in the file; validates
  first) and `setting_location(key)` (where a key goes in `config.yml`).
- **Suggested flow (the CLI's):** a dry run with the project's runtime config; show the suggestions (setting,
  value, "n of m follow it" or "from the dbt project"), let the user pick; save the accepted ones in the
  project's settings; run the import with the new runtime config. Importing again then suggests nothing more,
  and entities store less: on the corpus, stored folders and schemas mostly drop to none.
- **`dbt_project_models` and the layer settings:** the suggested block keeps the layer blocks TurboVault
  wouldn't write with the project's current settings, so it is right whichever other suggestions are applied.
  Applied together with the folders and schemas, those layer blocks become redundant. The import compares the
  stored block without them, so it doesn't suggest a shorter block afterwards.

### What entities store now (relative to the settings in effect)

- A table's record source, load date and static part where they differ from what it inherits (the project's
  defaults with `[[ source_system ]]` / `[[ source_table ]]` filled in); the same values on all of a source
  system's tables go to the system.
- A table's delivery method where it differs from the project's `delivery_method` (with `single_batch` as the
  project's, multi-batch tables store `multi_batch`).
- Groups: a project without group tags or TurboVault's folders gets them from its subject folders (below
  `models/<layer>/`, folders holding several kinds of entity; `hubs/`, `satellites/`, ... are none).

### Packages (new project setting)

- **Runtime config `dbt_packages: list[dict]`** (`config.yml` `dbt_project.packages`): the dbt project's
  packages, as `packages.yml` lists them. A dbt import suggests them from `packages.yml` or `dependencies.yml`,
  else the pinned versions of `package-lock.yml`.
- **Generation** writes them into `packages.yml`, adding TurboVault's datavault4dbt entry when none of them is
  datavault4dbt (a premium package entry counts). Empty: `packages.yml` is TurboVault's own, unchanged.
- **Template:** `packages.yml.j2` gained the optional variable `packages_block`; a workspace copy that doesn't
  write the imported packages gets `TPL_003`.
- **Studio:** store the list with the project and pass it in the runtime config; a read-only list (or a YAML
  editor) in the project's dbt settings.

---

## 20. Round trip: what a dbt import reads back; generation fixes

**Status:** Released in 0.25.0 (Engine PR #238). Spec §12 (Phase 4c). A TurboVault project, generated, parsed by
dbt and imported, generates the same files again.

### What a dbt import does differently now

- **TurboVault's default descriptions aren't imported:** for example `Standard hub for CUSTOMER_H`, or
  `Source table from CRM`. Entities from a generated project get no description, so generation writes
  the defaults again. Real descriptions are imported as before.
- **A source system's spelling:** a generated `sources.yml` names a source in lowercase (`crm`), and its
  default table description keeps the system's name (`Source table from CRM`). The import names the system
  `CRM`.
- **Columns that differ in case only** (`C_NAME`, `C_name`; quoted identifiers) stay separate columns.
  Before, they merged into one.
- **A dependent child key renamed for its link (spec D23)** maps to the column the stage hashes, and the
  renaming derived column isn't imported (generation writes it again). Before, such a link was left out with
  `dbt.link_hub_ambiguous`.
- **Multi-active satellites** keep their keys' place among the columns, taken from the stage's hash diff.
  **Non-historized satellites** come in without delta detection, so the stage gets no hash diff for them.
- **Snapshot control logic columns** keep the spelling their YAML documents (`IS_ACTIVE`), and so do PITs
  reading them.
- **Logic rules are matched by column and component** (all imports, also JSON). A column with several
  intervals (daily, weekly, ...) used to keep only one rule after an import; it now keeps one per component.
  Rules are still never removed by an import.
- **A link column the link hash key hashes is a dependent child key**, also when `payload` lists it. It used to
  become two columns of one name, flipping between the two on every import.
- **Systems of pre-stages** (seeds, models reading no sources) are named by their stages and kept apart, each
  in a schema of its name. A system is where it lives, and dbt gives these none. A dbt source of the name moves
  the system to its own schema.
- **Re-importing the same artifacts changes nothing**, checked on real projects.
- **Suggested settings (item 19)** leave out what TurboVault writes anyway: its layer blocks in the
  `models:` block (compared with the project's current settings), the default paths and version in
  `dbt_project.yml`, and its own datavault4dbt entry in `packages.yml`.

### Generation changes

- **A stage's hash keys are ordered:** the hubs it loads, by name, then the hub keys its links reference,
  then the link keys. The database order used before changed between imports. Stages with several hash keys
  may change order once.
- **Each hash key once per stage:** hubs or links that name their hash keys alike used to make the stage list
  the key twice. That is a duplicate YAML key, and datavault4dbt kept the last. The stage now computes it
  once, for the first (hubs by name, then links by name). New validation warning
  `validate.stage.duplicate_hashkey` (legacy code `STG_006`) when they hash different columns: show it like
  `validate.stage.duplicate_hashdiff`. The TPC-H sample has one, on two of its test links.
- **A model with no settings gets no `config()` block.** dbt rejects an empty `{{ config() }}`, which such a
  model got with default tags off. `model_config()` now renders nothing for it.
- `[[ source_system ]]` / `[[ source_system_name ]]` work in every folder pattern (item 18).

---

## 21. Generating into an existing dbt project

**Status:** Released in 0.25.0 (Engine PR #238). Spec D17, §9.7.

Generating into an empty folder writes a complete dbt project, as before; Studio's generation into a temporary
folder for a ZIP download is unchanged. Generating into a folder that holds a dbt project whose
`dbt_project.yml` TurboVault didn't write behaves differently:

- **Kept project files:** TurboVault writes models, their YAML and source definitions, but not
  `dbt_project.yml`, `packages.yml` or `profiles.yml`.
- **Folder settings:** the project's folder settings apply. A model carries its layer's schema and
  materialization in `config()` where they give it none.
- **The report** lists what the models need from the project's files.

This is the way back for a project imported from a dbt project, and the only one when its stages read that
project's models (pre-stages).

- **The record:** every generated folder gets `.turbovault/generated.json`, listing the files TurboVault wrote
  and their checksums. ZIP downloads include it. Keep it: it lets a later generation into the unzipped folder
  tell TurboVault's own files apart and report the ones it no longer generates. A generation that kept a dbt
  project's own `dbt_project.yml` and `packages.yml` notes `"project_files": "kept"` in it; the CLI then keeps
  them without asking again (`--write-project-files` still replaces them).
- **New options** (`GenerationOptions`):
  - `write_project_files: bool | None = None`: None is automatic, True always writes the project files,
    False never does.
  - `remove_stale_files: bool = False`: deletes the files generated before and no longer generated, if
    unchanged since.
- **Skipping sources:** use the existing runtime config `export_sources`.
- **New issue codes** (`engine/services/generation/codes.md`), with the severity to show:

  | Code | Severity |
  |------|----------|
  | `render.project_files_kept` | info |
  | `render.project_needs_package` | warning |
  | `render.project_needs_vars` | warning |
  | `write.stale_file` | warning |
  | `write.stale_file_removed` | info |
  | `write.stale_file_changed` | warning |
  | `write.files_replaced` | info |
  | `write.sources_kept` | info |
  | `write.model_defined_twice` | warning |
  | `write.source_defined_twice` | warning |

- **Studio:** nothing required for ZIP downloads. If Studio ever writes into a user's repository (e.g. a Git
  integration), pass `write_project_files=None` and show the issues above, and offer "remove files TurboVault
  no longer generates" as `remove_stale_files`.

---

## 22. Output attributes of #235, consolidated

**Status:** Released in 0.25.0 (Engine PR #238). Spec D29. Relevant if Studio code was written against #235 (merged
to `main`, unreleased).

#235 and this branch both implemented issue #442 (per-model output attributes). `main` has #235; this branch
keeps the design the dbt import builds on and takes over #235's format and safety parts.

| Topic | #235 (on `main`) | Now |
|-------|------------------|-----|
| Storage | `generation_config` JSON field on 7 entity tables (migration `0019`) | `ModelOutput` rows (item 5) with a `framework` column. Migration `0026` moves stored values onto rows and drops the fields. |
| JSON format | `generation_config` | Unchanged: `generation_config` (item 13). Tags add to the default ones. |
| Location | `file_path` | Stored as the row's `folder`; `file_path` in JSON. |
| Back to the standard layout | `--standard-paths` / `GenerationOptions.use_original_paths` drops every stored attribute | `--standard-folders` / `use_model_folders` (item 18): only the folders change; names and settings stay. |
| Templates | Variables `model_alias`, `model_schema`, `model_database`, `model_tags`, `model_custom_config`, `v0_name`, `v1_name`, `satellite_v0_names` | Helpers `model_config(...)` and `model_tags(...)` write the `config()` block and tags; references `v0_name`, `v1_name`, `satellite_models`, `satellites[].model_name` (admin guide). #235's filters `quoted_list`, `config_literal`, `yaml_json` stay. |
| Template refresh | Migration `0020` updates unedited workspace copies of earlier bundled versions | Kept; migration `0027` also updates unedited copies of #235's version. |
| Collisions | `write.path_collision` before rendering | `validate.model.duplicate_name` for model names; `write.path_collision` for any two files of one path, before anything is written; `write.path_outside_output` kept. |
| Pre-stages | Stored config written into the pre-stage's `.yml`; `validate.prestage.ephemeral` with a stored materialization | Pre-stages have no SQL in TurboVault (item 1): only their name is stored. |
| Snapshot controls in a JSON import | Info / warning issues (`execute.snapshot_control_*`) | A plan entity (item 13); the two issue codes are gone. |

### Studio

- Read and write a model's settings as `ModelOutput` rows (item 5), not as `generation_config` on the entity.
- Use `--standard-folders` / `use_model_folders` where #235's option was offered.
- If the template editor lists variables, list `model_config` and `model_tags` instead of #235's `model_*`
  variables.

---

## 23. Projects in the admin's dropdowns

**Status:** Released in 0.25.0 (Engine PR #238). Django admin only; no data model, generation or API change.

A workspace holds several projects, and their columns and entities often share names (two projects importing
the same source). Before, the admin's dropdowns listed every project's items with identical labels, so a Hub
column's input mapping could not tell `Customer.C_NAME` of one project from that of another.

- **Labels:** every select and autocomplete list in the admin names the item's project:
  `[source] Customer.C_NAME · shop`.
- **Filtering:** on an existing object's page, the dropdowns offer only the items of that object's project
  (for inlines too: the page's object decides). On an add page the project isn't known yet: every project's
  items are offered, labelled, ordered by project.
- **Code:** `engine/admin_projects.py` (`ProjectFieldsMixin` on every admin and inline,
  `ProjectAutocompleteJsonView` as the admin site's autocomplete view). `project_path(model)` gives the lookup
  from any Engine model to its project (`project`, `source_table__project`, `hub_column__hub__project`, ...).

The Engine doesn't reject a reference across projects (a Hub column of one project mapped to a staging column of
another); the admin now makes it hard to create one by accident.

### Studio

- Nothing required. Studio's own pickers (input columns, Hubs of a Link, ...) should likewise offer only the
  current project's items.

---

## 24. Progress details

**Status:** Released in 0.25.0 (Engine PR #240). No data model change.

`ProgressEvent` (generation and import) has a new field `detail`: small JSON values that say what a stage did.

- Every stage's `done` event carries a summary: generation build (entities by type), validate (errors,
  warnings), plan (files planned, by entity type), render (files), write (files, bytes); import parse (what was
  read), validate (errors, warnings), plan (planned actions), execute (entities applied).
- Generation render and write send one `in_progress` event per file, the import's execute stage one per entity
  applied: `current` (1-based), `total`, and the file's path or the entity's type, name and action ("Created hub
  CUSTOMER_H").
- A `BaseException` raised by the callback stops the run and propagates; during an import's execute it rolls
  the transaction back. An `Exception` is still ignored.
- Engine docs: import pipeline, generation pipeline (the `detail` keys of each stage).

### Studio

- Optional: a run log and progress bars with real counts. The `detail` keys are part of the contract.

---

## 25. Workbook prejoins and effectivity

**Status:** Released in 0.25.0 (Engine PR #241). **Breaking change** for re-imports (below).

Excel and SQLite imports take what the link, effectivity satellite and PIT sheets say, and report what they
can't use:

- A link row's `prejoin_*` columns create the prejoin (one per pair of tables and join) and map the link to the
  prejoined column. **Breaking:** re-importing such a file changes that link's hash key inputs.
- The `effectivity_satellite` sheet sets each parent Hub's or Link's effectivity satellite flag. New warning
  `entity.imported_differently`: the sheet's name and columns are not imported; a PIT no longer tracks it.
- Source column names that differ only in case are one column. Link rows beyond a Hub's keys, Links connecting
  fewer Hubs than they need, and PIT rows that disagree are reported (`entity.invalid_configuration`).
- Issues name the file by the source's `display_name`.

### Studio

- Issue copy for `entity.imported_differently`.
- Release note: re-importing a workbook whose link rows prejoin changes those Links' hash keys.

---

## 26. Links without hubs; tables prejoined more than one way

**Status:** Released in 0.25.0 (Engine PR #242).

- A **non-historized Link may connect no Hub**: its hash key is hashed from its dependent child keys alone. A
  standard Link with one Hub is allowed, with the warning `validate.link.too_few_hubs`. New error
  `validate.link.no_hashkey_input` (`LNK_005`): a Link with no Hubs and no dependent child keys.
- **Two tables can be prejoined more than one way** (a customer's billing and shipping country). A prejoin is
  identified by its tables and join columns; the import names a pair's prejoins by their join
  (`orders->customers (customer_id = id)`). Two prejoins of a table giving a stage column the same name are an
  error.
- **dbt project import:** an nh_link without `foreign_hashkeys` is imported with its hash key's columns as
  dependent child keys; `prejoined_columns` entries with the same join are one prejoin; a PIT reading an
  effectivity or record-tracking satellite is imported without it (warning); a second effectivity or
  record-tracking satellite of one Hub or Link is reported (`entity.imported_differently`).

### Studio

- Allow non-historized Links without Hubs and standard Links with one Hub; copy for both codes.
- Prejoin pickers: a table may have several prejoins to the same table; tell them apart by their join.

---

## 27. Previews of an entity's or a project's models and project files

**Status:** Released in 0.25.0 (PR #244). Module `engine.services.generation.preview`, exported from
`engine.services.generation`.

Rendered in memory by the stages of a real generation (build, plan, render): nothing is written and no
generation run is recorded. All three take the `runtime_config` and `options` (`GenerationOptions`) a caller
gives `generate()`, so the preview matches its generation: Studio passes its settings, `use_db_templates=False`
and its `templates_override`. Without them, the project's `config.yml` and the database templates apply (the
admin's "Generated dbt models" view).

| Function | Returns |
|----------|---------|
| `generated_models(entity, *, runtime_config=None, options=None)` | `list[GeneratedModel]`: the dbt models of one entity (source table, Hub, Link, Satellite, PIT, reference table, snapshot control) in generation's order of kinds. |
| `project_models(project, *, runtime_config=None, options=None)` | `list[EntityModels]`: every entity's models, rendering the project once. Entities in generation's order of layers (source tables, snapshot controls, Hubs, Links, Satellites, PITs, reference tables), each type by name. |
| `project_files(project, *, runtime_config=None, options=None)` | `ProjectFiles(dbt_project_yml, packages_yml)`: the project files as a generation into an empty folder writes them, e.g. to start a hand-edited `dbt_project.yml` from. |

- `GeneratedModel`: `kind` (a `ModelOutput` kind), `model_name`, `path` (the `.sql` file relative to the dbt
  project; `None` when nothing is generated for it: a pre-stage, a v1 view switched off, an entity the plan
  skips), `stored` (the stored `ModelOutput` fields that are set), `config_block` (the model's `config()` call).
- `EntityModels`: `entity_type` (the entity's field on `ModelOutput`: `source_table`, `hub`, `link`,
  `satellite`, `pit`, `reference_table`, `snapshot_control`), `entity_id`, `entity_name` (physical name; a
  snapshot control's name), `models`.
- The options' `entity_selection` doesn't apply: the preview selects. A source table or snapshot control renders
  the whole project; `generated_models` for many entities is slower than one `project_models`.

### Studio

- Model outputs UI (item 5): the resolved name, path and `config()` next to the stored values, per entity and
  for the whole project.
- The manual `dbt_project.yml`: prefill it from `project_files()` instead of rendering the template with
  Studio's own variables (it then includes the imported settings, the folders and the packages).

---

## 28. What only the dbt output applies

**Status:** Released in 0.25.0 (PR #244). Module `engine.services.generation.frameworks`.

Most settings added for the dbt import are datavault4dbt parameters or dbt concepts the SQLMesh output has no
counterpart for. The module lists them:

- `DBT_ONLY_FIELDS`: `DbtOnlyField(model, field, value=None)` entries, e.g. `Satellite.disable_hwm`,
  `HubSourceMapping.stage_hashkey_name`, and `HubColumn.column_type` = `additional_column` (a choice value).
  `DBT_ONLY_BY_MODEL` maps a model to its whole fields; `is_dbt_only(model, field, value=None)` checks one.
- `DBT_ONLY_SETTINGS`: the `EngineRuntimeConfig` fields only the dbt output applies (project files, vars,
  sources, tests and profile; folders and materializations, default tags, stage options and delivery method, the
  names of pre-stages and effectivity or record-tracking satellites).
- Not listed: what both outputs apply (`Satellite.hashdiff_name`, `Satellite.create_v1_view`, `stage_naming`,
  the layer schemas, ...), and entity types the SQLMesh output doesn't render at all (PITs, reference tables,
  snapshot controls, reference Hubs, non-historized Links, Satellites other than standard ones, pre-stages):
  those are warned about by the SQLMesh renderer as before (`render.sqlmesh.unsupported.*`). `ModelOutput` rows
  are kept per framework.

New warning **`render.sqlmesh.settings_ignored`**, once per model the SQLMesh output renders that sets any of
them: "Hub 'hub_customer' sets what the SQLMesh output doesn't apply: high-water mark off, additional columns
(c_region), sources loading another hash key (role-playing), effectivity satellite." Before, the SQLMesh output
dropped them silently.

### Studio

- Mark these fields and settings as dbt settings in forms (a section of their own with a "dbt" mark), from the
  lists rather than a copy; a contract test against them keeps Studio in step.
- Issue copy for `render.sqlmesh.settings_ignored`.

## 29. Every setting a dbt project tells, also the ones that match

**Status:** Released in 0.25.0 (PR #245). `engine.services.imports.types.ProjectSettings` and `SettingSuggestion`.

`ProjectSettings.suggestions` lists only what differs from the project's settings (item 19), so a review of the
dbt project's conventions couldn't show the ones the project already follows. Now:

- **`ProjectSettings.found: dict[str, SettingSuggestion]`**: every setting the import inferred or copied, keyed
  like `suggestions`, whether it differs or not. Every key of `suggestions` is in `found`, with the same entry. A
  key in `found` but not in `suggestions` is one the project already follows.
- **`SettingSuggestion.current`**: the project's value it was compared with (from the runtime config the import
  was given, or the default that applies when the project sets none, e.g. TurboVault's packages).
- **`SettingSuggestion.source`**: where a copied value comes from (`dbt_project.yml`, `package files`); `null`
  for a value inferred from the models, names, tables or stages (`matching` and `total` say how many follow it).
- `use_delivery_method` is now found while it is on, too; `dbt_project_models` is found whenever the dbt
  project has a `models:` block, and suggested, as before, only when it differs apart from the layer blocks.
- Unchanged: `suggestions`, `is_empty()` (still about `suggestions`), the `dbt.setting_suggested` infos and the
  CLI's `--apply-settings`.

### Studio

- The import review lists `found`: each setting with the value found, "n of m follow it" or the source file,
  the project's `current` value, and whether it already matches (`key not in suggestions`). Applying the
  accepted ones is unchanged (`EngineRuntimeConfig.with_settings`).

---

## 30. dbt import feedback: YAML with tabs, column types, tests, shared pre-stages

**Status:** In review. Changes generated output (tests, `data_type`); migration
`0029_refresh_templates_tests_switch`. Fixes from the first users of the dbt import.

### YAML read as dbt reads it

The import read YAML with PyYAML's pure-Python loader. dbt uses libyaml's (`CSafeLoader`), which accepts tabs at
the ends of lines, between a key and its value and before a comment. A project dbt parsed failed here: a model
with `dbt.model_render_failed` or `dbt.value_invalid` ("found character '\t' that cannot start any token"), an
unreadable `dbt_project.yml` or package file with an aborted import. The `yaml_metadata` blocks, `fromyaml`,
`dbt_project.yml` and the package files are now read with dbt's loader (`engine.services.imports.dbt.yaml_loading`).

**Studio:** nothing; such projects import now.

### No empty `data_type`

A source column without a type (a dbt project imported without its catalog) was written as `data_type: ""` in
the sources file. It now gets no `data_type`.

**Studio:** nothing.

### The tests setting works

`generate_tests` (config `output.generate_tests`, runtime config, Studio's workspace and project setting and
generation wizard) existed, but the templates ignored it: every model's YAML had its tests.

- Generation passes it to every model template as `generate_tests`. The bundled YAML templates write each
  `data_tests:` block inside `[% if generate_tests %]`. Anyone else rendering a template (a preview) gets `True`,
  an environment global.
- A Satellite's v1 view has no tests of its own any more, whatever the setting: it repeats its v0 table, whose
  tests cover the same rows.
- Migration `0029` refreshes unedited workspace copies of 0.25.0's model YAML templates. Edited copies and
  custom templates keep writing their tests until they use the variable.

**Studio:**
- The setting needs no change; its help text can say that it removes every test from the models' YAML.
- Add `generate_tests` to the template variables Studio documents (`export_model_template_context`), and
  tell users who stored their own YAML templates that those keep their tests until they use it.

### Several stages on one pre-stage

TurboVault has one stage per source table, so a second stage on a pre-stage model is a second pre-stage
table whose stored pre-stage name is that model. The dbt import already created such tables (spec §7.2); the
Engine then refused them:

- `validate.model.duplicate_name` no longer counts pre-stages sharing exactly one name. A pre-stage named like
  a generated model (or names differing only in case) is still an error.
- `ModelOutput.clean()` lets a `prestage` row share its name with other `prestage` rows. Any other kind with
  that name still clashes, both ways.
- `render.prestage.maintained_in_dbt` and `render.sqlmesh.unsupported.prestage` come once per model; the
  first names every stage reading it ("stages 'a' and 'b' read it with ref()").

**Studio:** an action that adds another stage on a pre-stage: a new pre-stage table (its own physical name, unique
in its source system) with the columns the stage reads, and a `ModelOutput(kind="prestage", model_name=<the
model>)`, validated with `full_clean()`.

---

## 31. Business Vault left out; groups below kind folders; source systems by name

**Status:** In review. Spec D31–D33. **Breaking change** (source systems), so a minor release: Studio's pin
`>=0.25.0,<0.26.0` has to move. Migration `0030_source_systems_unique_by_name`.

### The Business Vault is left out (D31)

A Business Vault builds business Hubs, Links and Satellites with the Raw Vault's datavault4dbt macros, so the
dbt import took them for Raw Vault entities. Models in a folder named like a Business Vault (`business_vault`,
`businessvault`, `business_data_vault`, `bv`, `bdv`, anything ending in `_business_vault`, after a leading
number such as `40_`) are now left out, except what TurboVault models there itself: PITs, reference tables and
snapshot controls. A model there that can't be read keeps its error.

`DbtSource` has two new fields:

| Field | Default | Meaning |
|-------|---------|---------|
| `import_business_vault` | `False` | Import the Business Vault's Hubs, Links and Satellites too |
| `exclude_folders` | `[]` | Folders of the dbt project whose models aren't imported (not even read), relative to the project, e.g. `models/marts` |

New issue code `dbt.models_left_out` (info, parse stage): one per folder, with the count per macro, located at
the folder (`IssueLocation.file`). It replaces a `dbt.model_not_mapped` note per model of those folders.

**Studio:**
- On the dbt import's files step: a switch "Import the Business Vault's Hubs, Links and Satellites" (off) and a
  list of folders to leave out; pass both into `DbtSource`.
- Copy and Troubleshooting for `dbt.models_left_out`.

### Groups below kind folders (D32)

A project laid out as `models/raw_vault/hubs/customer/`, `models/raw_vault/satellites/customer/` got no groups.
An entity's subject folder is now the first folder below the one all Hubs, Links and Satellites share that
isn't named after a kind of model. The folder patterns follow per kind
(`folders.hub = models/raw_vault/hubs/[[ group ]]`), so the models store no folder of their own once the
suggestions are applied.

**Studio:** nothing; such projects get groups and per-kind folder suggestions (`folders.hub`, `folders.link`,
`folders.satellite`, ...), which Studio's settings step already shows.

### Source systems are identified by their name (D33)

TurboVault had one source system per schema (unique project, schema and database). A dbt project often reads
several systems from one schema, one dbt source each, and the import merged them.

- `SourceSystem` is unique by its name in the project (constraint `source_system_name_per_project`). Several
  systems may share a schema. Migration `0030` first renames names that weren't unique, keeping the oldest:
  `<name> (<schema>)`, numbered if that is taken.
- Every import matches the project's systems by name. A name the project doesn't have is the project's system in
  its schema when that is unambiguous (one system there not matched by another name of the file, one new name
  for it): a rename, as before. Otherwise it is a new system. Source tables are matched within their system.
- The dbt import makes a system per dbt source. The warning that two dbt sources read one schema is gone.
- A workbook (Excel, SQLite) that gives one system name two schemas gets two systems: the second schema's is
  named `<name> (<schema>)`, with an `entity.duplicate_name` warning. Before, a name and schema pair was one
  system.
- Generation writes a dbt source per system; two in one schema are two `sources:` entries with the same
  `schema`. Two names giving the same dbt source name are still `NAM_008` (error).

**Studio:**
- `create_source_system` (and any update or rename) refuses a duplicate **name**, not a second system in a schema
  (today: `duplicate_source_system` on `schema_name`). Move the error to the `name` field.
- Check where else Studio identifies a system by its schema (for example the connectors' handoff) and use the
  name or the id instead.
- Tell users: a project upgraded with migration `0030` may have systems renamed to `<name> (<schema>)` where two
  had one name.

---

## 32. Link Hubs by relationships tests; Data Vault models without datavault4dbt; dispatch

**Status:** In review. Spec D34–D36. Ships with item 31 (minor release).

### A link's Hubs by its relationships tests (D34)

A link's foreign hash key that matches no Hub's hash key, or several, takes the Hub the link's `relationships`
test on that column names (`to: ref('customer_h')`). With such a test nothing is guessed. Before, a key naming
no Hub could be taken for the one Hub the link already references, which made a link to two Hubs a self-link.
A tested model that isn't an imported Hub still leaves the link out (`dbt.link_hub_ambiguous`). The message now
says why: in a left-out folder, no datavault4dbt hub macro, another macro, a skipped Hub, or a model of another
project.

**Studio:** nothing.

### Data Vault models built without datavault4dbt (D35)

A model without a Data Vault call that sits among the Data Vault gets the warning `dbt.entity_not_datavault4dbt`
instead of the info `dbt.model_not_mapped`. "Among the Data Vault" means in a folder with Hubs, Links,
Satellites, PITs or reference tables built with datavault4dbt, or read by one (ref() or a relationships test).
It isn't imported and stays in the dbt project.

**Studio:** copy and Troubleshooting for `dbt.entity_not_datavault4dbt`; in the import review, group it with the
warnings.

### dispatch for datavault4dbt (D36)

dbt (1.12, checked) searches the root project before an installed package's namespace when `dbt_project.yml`
has no `dispatch` for it. So a dbt project's own versions of datavault4dbt's macros (`default__hub` in
`macros/`) apply when TurboVault generates into that dbt project. A package of the team's own needs a
`dispatch:`.

- New project setting `datavault4dbt_dispatch` (runtime config field; `config.yml` `dbt_project:`): a list of
  packages dbt searches for datavault4dbt's macros before datavault4dbt. Set, the generated `dbt_project.yml`
  gets `dispatch: [{macro_namespace: datavault4dbt, search_order: [..., datavault4dbt]}]`. That replaces a
  dispatch for datavault4dbt in `dbt_project_settings` and keeps other namespaces'. Empty (default): nothing is
  written. dbt only (`frameworks.DBT_ONLY_SETTINGS`).
- The dbt import suggests it from the project's dispatch for datavault4dbt (the packages before datavault4dbt in
  its `search_order`). That dispatch entry leaves the suggested `dbt_project_settings`.
- New issue code `dbt.macros_overridden` (info): the project's own versions of datavault4dbt's macros, with their
  files.

**Studio:**
- A project setting (and workspace default, if Studio inherits dbt settings) "Packages searched before
  datavault4dbt": a list of package names. Pass it to the runtime config, mark it dbt-only, offer it in the dbt
  import's settings step, and keep it in the dbt project files preview.
- Copy for `dbt.macros_overridden`.

---

## 33. Generating into an existing dbt project: issue #248

**Status:** In review. Follow-ups Studio found while building its delivery into an existing dbt project (Studio
ADR 0047), Engine issue #248.

### Record entries outside the output folder

`remove_stale_files` deleted every recorded file this run didn't write when its checksum matched, without
checking that the path stays inside the output folder. The record (`.turbovault/generated.json`) is a committed
file of the dbt project, so anyone committing to it could make a generation delete a file elsewhere. An entry
that is absolute or leads outside the folder (`..`, a symbolic link) is now ignored and reported: new warning
`write.record_entry_ignored`. It is never read or deleted, and leaves the record.

### Runs of part of the model

With an `entity_selection`, every recorded file the run didn't select was reported as stale. Worse, an
unselected file changed since TurboVault wrote it left the record. Such a run now reports no stale files and keeps
the record entries of the files it didn't write as they are.

### File paths on write issues

New field `IssueLocation.paths` (generation issues): the files of the output folder an issue is about, relative to
it, POSIX. Set on `write.stale_file`, `write.stale_file_changed`, `write.stale_file_removed`,
`write.files_replaced` (all the files), `write.sources_kept` (the replaced file, then the file keeping the
tables), `write.model_defined_twice` / `write.source_defined_twice` (TurboVault's file, then the project's),
`write.path_collision`, `write.path_outside_output`, `write.io_error` and `write.record_entry_ignored` (the
record).

### Faster on large dbt projects

The check for models and sources defined twice walks the model paths once and parses a project's YAML file only
when a `name:` in it is one TurboVault wrote, with libyaml's loader. On a project of 3,000 models and 1,500
YAML files it took 0.3 s instead of 2.8 s. `DbtTarget.resources()` lists file names only (and reads snapshot
files), so it stays as it is.

**Studio:**
- Read the files from `issue.location.paths` instead of the messages or the record.
- Drop the workarounds: ignoring record paths outside the folder, and reporting no stale files on selection runs.
  The Engine does both now.

## 34. Source tables without a stage; what a pre-stage reads

**Status:** In review. Testers importing real dbt projects lost the dbt sources their pre-stages read: Studio
didn't show them, and the generated sources.yml left them out, so the pre-stage's `source()` calls failed. Spec
D37 supersedes D16.

### Data model (migration `0031_source_table_generate_stage_and_reads`)

| Model / field | Type | Default | Notes |
|---------------|------|---------|-------|
| `SourceTable.generate_stage` | boolean | `True` | Off: generation writes no stage for the table; it is only declared (sources.yml for a physical table). Existing tables keep their stage. |
| `SourceTable.reads` | many-to-many to `SourceTable` (`related_name="read_by"`) | empty | For a pre-stage: the source tables its model reads, directly or through other models of the dbt project. |

### Generation

- A table whose stage is off gets no stage, in dbt and SQLMesh output. A physical one stays in sources.yml.
- A Hub, Link or Satellite loading from such a table fails validation: new error `validate.stage.not_generated`
  (`entity` the entity, `location.field` `source_table`), "Hub 'X' loads from 'CRM.ADDRESS', which has no
  stage: turn on the table's stage, or load the Hub from another table".
- A pre-stage whose stage is off still has its model name, so prejoins can read it with `ref()`.

### dbt import

- Every source the root project declares (outside the excluded folders) is imported. One no stage reads gets
  `generate_stage` off: a pre-stage's or a prejoin's input, or a source only other models read. New info
  `dbt.sources_without_stage` lists them (up to 10). Before, only sources a stage read were imported, and a
  source only a prejoin read got a stage the dbt project never had.
- Each pre-stage gets `reads`: the project's dbt sources upstream of its model (not a package's).
- A pre-stage the naming pattern would give a dbt source's name (`pstg__crm__address` reading
  `source('crm', 'address')` becomes table `address`) is named after its model instead, `pstg__crm__address`.
  Its stage keeps the dbt project's model name. **Projects imported before:** importing again turns the old
  pre-stage table `address` into the stage-less dbt source and creates the pre-stage `pstg__crm__address`, whose
  stage the Data Vault now loads from.

### JSON export and import

`sources[].tables[]` has `generate_stage` (boolean) and `reads` (a list of `{source_system, table_name}`). The
import writes a pre-stage after the tables it reads, and leaves out of `reads` a table it doesn't import. An
export from before leaves both unchanged. Excel, SQLite, IRiS and catalog imports leave them unchanged too.

### Studio

- A switch "Generate a stage" on a source table (off: "Declared only, no stage"), and a note on the tables lists.
- On a pre-stage, the tables it reads; on a source table, the pre-stages reading it.
- Mapping an entity onto a table without a stage: turn the stage on, or refuse it (else generation fails with
  `validate.stage.not_generated`).
- Copy for `dbt.sources_without_stage` and `validate.stage.not_generated`.
- Change reports of imports: `reads` changes are recorded as members added and removed (path
  `reads/<system>.<table>`), and `generate_stage` as a field change.

## 35. Model YAML switch; Hub sources without repeated keys; generate --on-error

**Status:** In review.

### Whether a model gets its YAML file

- **Project setting** `model_yaml` (runtime config; `output.model_yaml` in `config.yml`): a mapping from model
  kind to boolean. The kinds are those of `ModelOutput.Kind` without `prestage`: `stage`, `hub`, `link`,
  `satellite_v0`, `satellite_v1`, `effectivity_satellite`, `record_tracking_satellite`, `pit`,
  `reference_table`, `snapshot_control_v0`, `snapshot_control_v1`. A kind left out gets its YAML. Listed in
  `DBT_ONLY_SETTINGS` (SQLMesh models have no YAML).
- **Per model** `ModelOutput.generate_yaml` (nullable boolean, migration `0033_model_output_generate_yaml`):
  empty follows the project's setting for the model's kind; set, it wins. It counts as a stored field: the
  model listing (`generated_models`) reports it in `stored`, and a row whose only stored value is
  `generate_yaml` is a real row.
- JSON export and import: `generation_config.dbt.<kind>.generate_yaml`.
- A model without its YAML has no description, columns or tests in the generated project, and gets no
  `render.template_not_found` ("YAML file is missing") warning.

### Hub sources without repeated keys (generated output changes)

The bundled Hub and Reference Hub templates write a source's `bk_columns` (`ref_keys`) only where its stage
names the keys differently from the Hub. datavault4dbt takes the Hub's `business_keys` (`ref_keys`) for a
source that names none, so the models do the same with less YAML. Migration
`0032_refresh_templates_hub_source_keys` refreshes unedited workspace copies of the previous Hub templates. A
workspace's own Hub template keeps its behaviour.

### `turbovault generate --on-error`

`--on-error best-effort|fail-fast` (default best-effort), as `turbovault import` takes it. `--mode
strict|lenient` (default was strict) is hidden and deprecated. The Engine's MCP `generate_dbt` defaults to
`lenient`. Studio is not affected: it passes the error strategy itself.

**Studio:**
- Workspace and project settings: one switch per kind, passed as `model_yaml`.
- Each model in an entity's dbt models card: "Generate YAML", with Inherit / On / Off (`generate_yaml`).
- Generated output changes for Hubs with sources that name their keys like the Hub: no `bk_columns`.

## 36. Non-ASCII letters in Data Vault names; length limit in bytes

**Status:** In review.

Data Vault names (naming rule A: Hub, Link, Satellite, PIT, reference table and snapshot control names, hash
keys, key, alias and derived columns, schemas, …) accept letters of any alphabet: a letter or `_` first, then
letters, digits and `_`. Before, only `^[A-Za-z_][A-Za-z0-9_]*$` was accepted, so a Hub business key named after
a source column like `Straße` was an `entity.invalid_name` error: `fail_fast` stopped the import, `best_effort`
left the Hub and everything depending on it out.

- A Data Vault name with non-ASCII characters is now a **warning**: `entity.non_ascii_name` on import,
  `NAM_010` / `validate.name.non_ascii` before generation. Tested on Postgres with datavault4dbt 2.4.0: datavault4dbt
  changes the case of column names with Unicode rules (`ß` → `SS`) in some macros and not in others, and Postgres
  folds only ASCII letters, so Satellite v1 views and stages with such derived columns fail. Other warehouses are
  untested.
- A stage column that is another entity's column (a Satellite's renamed column, a Hub or Link column's
  transformation) gets the warning once, on that entity, not again on the stage.
- **Length limit** (`entity.name_too_long`, `NAM_005` / `validate.name.too_long`): counts UTF-8 bytes instead of
  characters, as Postgres does (63 bytes; `kontostand_ääää…` with 41 characters has 71 bytes and was cut without a
  report). Its severity is now **info** instead of warning: only Postgres truncates at 63, and the Engine doesn't
  know the target warehouse. `ValidationResult` has a new `infos` list (`add_info`); `turbovault model validate`
  and the MCP `validate_model` / dry-run responses list them under `infos`.
- Spaces, hyphens, quotes and other punctuation stay errors (`entity.invalid_name`, `NAM_001`).
- Case collisions compare names with `casefold()`, so `STRASSE` and `straße` collide (`NAM_002`).
- Source names: unchanged. A source table or column with non-ASCII characters still counts as needing quoting
  (`NAM_003`) and is quoted in `sources.yml`.

**Studio:**
- Naming rule A in Studio's validation (#451): accept letters of any alphabet, warn about non-ASCII characters,
  as `engine.services.naming.is_dv_name` and `non_ascii_reason` do.
- Length limit (#451): count bytes and make it an info, as `engine.services.naming.too_long_reason` does; if Studio
  knows the project's warehouse, it can show the hint only for Postgres.
- Copy for `entity.non_ascii_name` and `validate.name.non_ascii`; show `validate.name.too_long` as an info.
