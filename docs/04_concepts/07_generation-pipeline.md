---
sidebar_position: 7
sidebar_label: Generation Pipeline
title: Generation Pipeline
---

# Generation Pipeline

The Generation Pipeline is the engine subsystem that turns the **stored
metadata** of a project into one of four artifacts:

- a complete **dbt project** (a tree of SQL models and YAML schemas),
- a complete **SQLMesh project** (a tree of Python model files using datavault4sqlmesh factories),
- a **JSON export** of the full Data Vault model, or
- a **DBML diagram** for entity-relationship visualisation.

It is the single code path used by:

- The `turbovault generate` CLI command.
- The Turbovault Studio backend.
- Direct Python callers via `engine.services.generation.generate()`.

> **See also:** [`turbovault generate` CLI reference](../02_getting-started/01_cli-reference.md#turbovault-generate) and [`turbovault generation-history`](../02_getting-started/01_cli-reference.md#turbovault-generation-history). The shape of the pipeline mirrors the [Import Pipeline](06_import-pipeline.md); reading that page first is the fastest way to understand this one.

---

## What the pipeline does

```
   Project (Django ORM)
        │
        ▼
   [1 Build]  ──▶  [2 Validate]  ──▶  [3 Plan]
        │                                  │
        ▼                                  ▼
   [6 Report]  ◀── [5 Write]  ◀── [4 Render]
```

Each stage produces typed output for the next, records its duration in
`timings_ms`, and can emit `Issue`s into the final report.

| Stage | What it does |
|-------|--------------|
| **Build** | Reads the Django ORM into a target-agnostic `ProjectExport` Pydantic model (via the existing `ModelBuilder`). Failure here is fatal — nothing downstream can do anything without an export. |
| **Validate** | Runs the model-level invariants from the [Validation Rules](03_validation-rules.md) catalog. Every violation becomes an `Issue` with `stage="validate"`, a stable `validate.*` code, and an `entity` reference. Skipped if `options.skip_validation=True`. |
| **Plan** | Walks the `ProjectExport`, applies the [entity selection filter](#selective-generation), and produces a `GenerationPlan` — per-entity-type counts of artifacts the pipeline will emit. |
| **Render** | Produces `GeneratedArtifact` objects **in memory**. dbt rendering wraps the existing `DbtProjectGenerator`; SQLMesh rendering calls `render_sqlmesh()`; JSON/DBML rendering wraps the existing exporters. Render-time problems become `render.*` issues. |
| **Write** | Persists each rendered artifact to disk under the resolved `output_path`. Skipped in dry-run mode. Optional ZIP archive for dbt. Records the files it writes in `.turbovault/generated.json` and reports the ones generated before and no longer generated (`write.stale_file`). It deletes them only with `remove_stale_files`. For dbt it then reports models, model YAML and source tables the folder defines twice. An existing dbt project, whose `dbt_project.yml` TurboVault didn't write, keeps its project files (`write_project_files`, spec D17). |
| **Report** | Persists a `GenerationRun` audit row and returns a structured `GenerationReport` to the caller. |

The same pipeline runs for all four output types — only the plan,
renderer, and writer specialise per type.

---

## Output types

| `output_type` | Plan emits | Renderer | Writer behaviour |
|---------------|------------|----------|------------------|
| `dbt` | One SQL + one YAML file per entity, plus `dbt_project.yml`, `packages.yml`, `sources.yml`. Standard / multi-active satellites also get a `_v1` view when enabled. A [pre-stage](01_domain-model.md#35-pre-stages) gets no file: its model belongs to the dbt project, and its stage reads it with `ref()`. A warning per pre-stage (`render.prestage.maintained_in_dbt`) says to generate into the dbt project that contains the model. The same holds for a snapshot control's v0 model maintained in the dbt project (`v0_maintained_in_dbt`): only its logic model is generated (`render.snapshot_control.v0_maintained_in_dbt`). | `DbtProjectGenerator` (via a temp directory the writer then relocates). | Writes the tree under `output_path/`; optionally creates a sibling `.zip`. |
| `sqlmesh` | One Python file per entity (stage, hub, link, satellite), plus `config.yaml`, `config.json`, `requirements.txt`, `README.md`, and `models/__init__.py`. Standard / multi-active satellites also get a `_v1` view when enabled. Unsupported entity types (PITs, reference tables, non-historized links, multi-active / effectivity / non-historized / reference satellites) are skipped with a `warning` issue rather than failing the run. **Prejoins** aren't supported yet either: hash keys, hash diffs and derived columns that read prejoined columns are left out of the stage, and the hubs, links and satellites that use them are skipped with a warning. Nor are **pre-stages** (models of the dbt project, which SQLMesh can't read): each gets a `render.sqlmesh.unsupported.prestage` warning, and the stages reading them and the hubs, links and satellites loaded from those stages are skipped (`render.sqlmesh.prestage_dependent_skipped`). Settings only the dbt output applies (datavault4dbt parameters such as the high-water mark or the stage options, role-playing hash keys, additional columns; listed in `engine.services.generation.frameworks`) are named per model in a `render.sqlmesh.settings_ignored` warning, and the model is rendered without them. | `render_sqlmesh()` — a pure function that builds artifacts in memory without touching the filesystem. | Writes the tree under `output_path/` (shares the dbt writer path). |
| `json` | One artifact, regardless of project size. | `JSONExporter`. | Writes a single `.json` file at `output_path`. |
| `dbml` | One artifact, regardless of project size. | `DBMLExporter`. | Writes a single `.dbml` file at `output_path`. |

For all output types the report's `artifacts` list is the single source
of truth for what was produced.

---

## Error strategy

Controls what happens when individual entities fail to render.

| Strategy | Behaviour |
|----------|-----------|
| `best_effort` *(default)* | Skip the failing entity, record a `render.*` issue, keep going. Final status is `partial_success` if anything was written. Entities with a name error (`validate.name.*`), and the entities that depend on them, are left out before the plan (`validate.name.entity_left_out`): the templates rely on valid names. An invalid stage/raw vault/business vault schema stops the run. |
| `fail_fast` | Abort at the first error in any stage; nothing is written. |

CLI flag: `--mode lenient` (maps to `best_effort`) or `--mode strict`
(maps to `fail_fast`).

Errors in the caller's project-level input — `render.invalid_global_vars`,
`render.invalid_profiles` and `render.literal_secret_in_profile` — stop the
run before the write stage under **both** strategies. Nothing is written and
no ZIP is created, so an earlier run's output stays untouched, and the status
is `validation_failed`.

---

## Dry-run mode

`options.dry_run=True` runs stages 1–4 (build, validate, plan, render),
then **stops before the write stage**. The artifacts are still produced
in memory so render-time problems (template not found, undefined Jinja
variable) are surfaced — something the old `--dry-run` did not catch.

CLI flag: `--dry-run`.

A dry-run still persists a `GenerationRun` row with `is_dry_run=True`,
so you can browse the planned diff via `turbovault generation-history`.

Use a dry-run when:

- You want to preview the impact of generation without touching disk.
- You want a structured machine-readable validation result for CI.
- You want to confirm a destructive scenario before committing to it.

---

## Selective generation

The pipeline supports narrowing the scope of a run via
`options.entity_selection`. This is used by the Studio's metadata editor
to render the SQL/YAML for a **single entity** (e.g. previewing one
hub's generated code inline), and by CLI users who only want to refresh
part of their project.

```python
class EntitySelection(BaseModel):
    include_entity_types: set[str] | None = None   # {"hub", "link"}
    exclude_entity_types: set[str] | None = None   # {"satellite"}
    include_groups: set[str] | None = None         # {"sales"}
    exclude_groups: set[str] | None = None
    only_entities: list[EntityRef] | None = None   # explicit (type, name) allowlist
```

All criteria AND together; within each criterion the values OR together.
`only_entities`, when set, is an explicit allowlist that overrides every
include/exclude rule. An entirely empty selection means "emit everything"
— the default.

### Stage-by-stage semantics

- **Plan** consults the selection and only counts (and later only
  renders) entities that pass the filter.
- **Validate** runs over the full `ProjectExport` (so cross-entity
  invariants are still checked), but only `Issue`s targeting selected
  entities reach the report. Previewing one hub doesn't pollute the
  output with unrelated satellite errors elsewhere in the project. (With
  [`build_selected_only`](#building-only-what-a-preview-needs), the export
  holds part of the project; names are still checked against all of it.)
- **Render** walks only the planned entities. For a single-entity dbt
  selection this typically produces 1–2 artifacts (`sql_model` +
  `yaml_schema`).

### CLI flags

All of these are optional and repeatable:

```bash
turbovault generate --type dbt \
    --include-type hub --include-type link \
    --exclude-type satellite \
    --include-group sales \
    --exclude-group experimental \
    --only hub:hub_customer \
    --only link:lnk_customer_order
```

### In-memory previews

`options.return_content=True` makes the renderer attach the rendered
string to each `GeneratedArtifact.content` field. Combine with
`dry_run=True` and an `only_entities` selection to get a single hub's
generated SQL+YAML as strings without ever touching disk — exactly what
the Studio's metadata editor uses for the preview pane.

```python
report = generate(
    project=project,
    output_type="dbt",
    options=GenerationOptions(
        dry_run=True,
        return_content=True,
        entity_selection=EntitySelection(
            only_entities=[EntityRef(type="hub", name="hub_customer")],
        ),
        build_selected_only=True,
    ),
)
# report.artifacts[0].content holds the rendered SQL string.
```

### Building only what a preview needs

A selection decides which entities' models come out; the build still reads
the whole project. `options.build_selected_only=True` lets it read only what
the selected entities need, which on a large project is most of a preview's
time (2,000 entities: about 4 s, 0.3 s with it). It applies to an
`only_entities` selection; other selections, and runs without one, build
everything. Off by default: a real generation with a selection still writes
every stage and source.

The build then reads:

- the selected entities, and what their models need: a Satellite's parent,
  a Link's Hubs, what a PIT tracks and its Satellites, a reference table's
  Hub and their Satellites;
- the stages of the source tables those Hubs, Links and Satellites load from,
  each whole (every hash key and hash diff it computes), and the sources of
  those tables, the tables their prejoins join and the tables a pre-stage
  reads;
- every snapshot control.

A selection of a source table or another type builds everything.

Names are still checked against the whole project: the model-name and
case-collision checks use `ModelBuilder.whole_project_names()`, every model
and entity name a full export holds, read from the database. So the selected
entities' models and their issues are the same as a whole-project build's.
Issues about the rest of the project aren't there: an entity with a name
error isn't generated, and a whole-project build then also reports the
entities that depend on it as left out, and renders (and warns about) every
other stage.

Three functions answer narrower questions the same way, without recording a
generation run (`generated_models` builds only what the entity needs, as
above): which dbt models an entity or a whole project generates, with
each model's path, `config()` block and stored settings, and the project files
a generation writes. Each takes the `runtime_config` and `options` a caller
gives `generate()`, so a caller with settings and templates of its own (Studio)
sees what its generation writes:

```python
from engine.services.generation import generated_models, project_files, project_models

for model in generated_models(hub, runtime_config=config, options=options):
    print(model.kind, model.model_name, model.path)   # hub CUSTOMER_H models/30_raw_vault/CUSTOMER_H.sql

for entity in project_models(project, runtime_config=config, options=options):
    print(entity.entity_type, entity.entity_name, [m.model_name for m in entity.models])

files = project_files(project, runtime_config=config, options=options)
print(files.dbt_project_yml)
```

---

## Where files land

When `--output` is not supplied, the CLI defaults to the workspace's
conventional `exports/` folder under the project directory:

| Output type | Default path |
|-------------|--------------|
| `dbt` | `<workspace>/projects/<project>/exports/dbt_project/` |
| `sqlmesh` | `<workspace>/projects/<project>/exports/sqlmesh/` |
| `json` | `<workspace>/projects/<project>/exports/<project_slug>.json` |
| `dbml` | `<workspace>/projects/<project>/exports/<project_slug>.dbml` |

Explicit `--output`, `--sqlmesh-output`, `--json-output`, or `--dbml-output` always wins.
The fallback `./output/<slug>` is only used when the project has no
`project_directory` configured (e.g. ad-hoc or test projects).

## dbt project settings

Embedded callers (such as Studio) shape the generated `dbt_project.yml`
through `EngineRuntimeConfig`. The defaults reproduce the project the
engine has always generated, byte for byte.

| Field | Default | Effect |
|-------|---------|--------|
| `profile_name` | `default` | `profile:` in `dbt_project.yml`. |
| `control_schema` | `control` | `+schema` of `00_control`. |
| `control_materialization` | `table` | `+materialized` of `00_control`. |
| `staging_materialization` | `view` | `+materialized` of `20_staging`. |
| `raw_vault_materialization` | `incremental` | `+materialized` of `30_raw_vault`. |
| `business_vault_materialization` | `table` | `+materialized` of `40_business_vault`. |
| `model_specific_materializations` | `true` | Keep the own materialization of models that differ from their layer (see below); off, every model follows its layer. |
| `model_materializations` | `{}` | Per-model overrides of those own materializations, e.g. `{satellite_v1: table}`. Model kinds left out keep their default. |
| `global_vars` | `{}` | Rendered verbatim into the `vars:` block. |

### How a model's materialization is decided

Materializations are set on two levels:

1. **Layer** — `dbt_project.yml` sets `+materialized` per layer folder. Stages,
   hubs, links and (v0) satellites carry no `materialized=` in their
   `config()` block, so they always follow their layer. Changing a layer's
   materialization changes all of them.
2. **Model** — some models differ from their layer by nature. While
   `model_specific_materializations` is on (the default), they keep their own
   materialization in their `config()` block, which takes precedence in dbt:

   | Model | Layer | Own materialization |
   |-------|-------|---------------------|
   | Satellite `_v1` | raw vault | `view` |
   | Reference table | raw vault | `view` |
   | PIT | business vault | `incremental` |
   | Snapshot control v0 | control | `incremental` |
   | Snapshot control v1 | control | `view` |

   A model's own materialization is only written when it differs from its
   layer's. If the raw vault layer is `view`, for example, satellite `_v1`
   models carry no `materialized=` at all and simply follow the layer.

   With the defaults, every model is therefore built exactly as before these
   settings existed.

`model_materializations` overrides these defaults per model kind
(`satellite_v1`, `reference_table`, `pit`, `snapshot_control_v0`,
`snapshot_control_v1`), for example in `config.yml`:

```yaml
configuration:
  model_specific_materializations: true
  model_materializations:
    satellite_v1: table
```

With `model_specific_materializations: false`, these models follow their
layer as well, and `model_materializations` is ignored.

`turbovault project init --interactive` asks for both levels: first whether
to change the layer materializations, then whether these models keep their
own defaults, follow their layer, or get a materialization chosen for each
of them.

> **Derived views:** satellite `_v1` models and reference tables recompute
> load-end dates and current rows on every query. Made `incremental` — which
> happens when the switch is off and the raw vault layer stays
> `incremental` — each dbt run appends their rows again. Keep the switch on
> unless the raw vault layer is `table` or `view`.

Materializations must be dbt materialization names (`table`, `view`,
`incremental`, `ephemeral`, or a custom materialization) given as strings.
Anything else — including `None` — fails the run with
`render.invalid_materialization` before anything is written.

#### Subfolders

Models with a group are written to a subfolder of their layer
(`models/30_raw_vault/<group>/`), stages to one per source system
(`models/20_staging/<source_system>/`). dbt applies a folder's settings to
all of its subfolders, so these models follow their layer's materialization
and schema. The project's [folder patterns](../03_configuration/03_project-schema.md#folder-structure)
change this layout; `dbt_project.yml` then configures each layer on the fixed
part of its pattern, and a layer without a schema (`rdv_schema: null`) gets no
`+schema`.

The `15_prestaging` layer is only configured when the project has
[pre-stages](01_domain-model.md#35-pre-stages). Their models belong to the dbt
project, which places them there; TurboVault generates none. The layer takes
the staging layer's schema and materialization, except that an `ephemeral`
staging layer gives views: a stage reads its pre-stage's columns from the
database. A model's own `{{ config() }}` takes precedence.

The engine sets materializations per layer only; there is no setting per
subfolder. dbt itself supports it — a more specific folder in
`dbt_project.yml` wins over its parent:

```yaml
models:
  my_project:
    30_raw_vault:
      +materialized: incremental
      sales:                       # models/30_raw_vault/sales/
        +materialized: table
```

To use this, add the subfolder entries to `dbt_project.yml` yourself — in
Studio through the manual `dbt_project.yml`; a CLI run regenerates the file and
drops them. Folder names are the technical names of the group / source
system (lowercase, underscores; see the naming rules in
[Validation Rules](03_validation-rules.md)). A model's own materialization in its `config()`
block still takes precedence, so the model-specific materializations above
(satellite `_v1`, reference tables, PITs, snapshot controls) ignore subfolder
settings unless `model_specific_materializations` is off.

> **Raw vault history:** hubs, links and satellites collect history through
> incremental loads. Materialized as `table` or `view`, they only hold what
> the stage currently delivers.

> **Existing CLI workspaces:** `workspace init` copies the model templates into
> the database, and those copies take precedence over the bundled files. A
> workspace created before this change keeps its fixed `materialized=` in
> every model, so the layer settings have no effect there until the copies are
> refreshed with `python manage.py populate_templates --overwrite` — which
> also replaces any customised templates.

### Model names, folders and settings

Every model is named by the project's naming patterns (`stage_naming`,
`prestage_naming`, `satellite_v0_naming`, ...; hubs, links, PITs and reference
tables by their physical name) unless a
[model output](01_domain-model.md#101-model_output) stores a name. The builder
resolves every name once, and every reference follows it: a stage in its hubs,
links and satellites, a v0 table in its v1 view, satellites and the snapshot
control in a PIT, v1 views in a reference table. The export carries the
resolved names and settings as `output` (`v0_output`/`v1_output` for
satellites and snapshot controls, `effectivity_satellite_output` and
`record_tracking_satellite_output` for hubs and links).

**Folders.** A model with a stored folder is written there, relative to the dbt
project; otherwise it goes to its folder pattern. A satellite's v1 view without
a folder or pattern of its own follows its v0 table, an effectivity or
record-tracking satellite its parent, a snapshot control's logic its table.
`dbt_project.yml` configures schema and materialization for the layer folders
only, so a model in a folder outside its layer's gets them in its own `config()`
block (unless its settings say otherwise, or an imported `models:` block
configures its folder). A folder outside `models/` adds its top folder to
`model-paths`.

The project setting `use_model_folders` (`--standard-folders` for one run,
`GenerationOptions.use_model_folders` in the API) set to off writes every model
to its folder pattern instead; names and settings stay. A model then keeps the
settings its original folder gave it through an imported `dbt_project.yml`: those
that differ from its new folder's go into its `config()` block, and
`dbt_project.yml` keeps only the imported settings for every model. The
warehouse objects stay the same; only the files move.

**`config()` settings.** Templates write the block with
`[[ model_config(materialized=..., tags=[...]) ]]`, YAML templates the tags with
`[[ model_tags([...]) ]]`. The arguments are the template's defaults; stored
settings override them: `materialized`, `alias`, `schema`, `database`, then
further keys as they are stored. Stored tags are added to the template's
default tags, which the project setting `add_default_tags` turns off. With
nothing stored, the block is exactly the one written before model outputs
existed.

**YAML files.** Every model gets its `.yml` file (description, columns,
tests) unless the project turns its kind off (`output.model_yaml`, e.g.
`{satellite_v1: false}`; the kinds are those of model outputs, without
`prestage`) or the model's own setting does (`ModelOutput.generate_yaml`,
which wins). A model without its YAML gets no "YAML file is missing" warning.
An imported dbt project's models that the project describes in its own YAML
files have theirs off (spec D46).

**Sources files.** One file per source system, `source__<name>.yml` in the
sources folder, unless the system names the file its dbt project declares it
in (`sources_file`, shared by the systems naming it). A source is named as the
dbt project names it (`dbt_source_name`), else lowercase; its tables' stored
`identifier`, dbt properties and tests are written as they are. A table gets
no invented description and `columns:` only with columns; `output.source_columns:
described` lists only the columns with a description or a test (spec D48).

**Source models of a Hub.** A source's `bk_columns` (a Reference Hub's
`ref_keys`) are written only where its stage names the keys differently from
the Hub: datavault4dbt takes the Hub's `business_keys` (`ref_keys`) for a
source that names none.

**Tests.** YAML templates write a column's tests through
`data_tests(column, *tests)`, which keeps the tests the project generates: none
with `output.generate_tests` off (default on), and none that `output.tests`
turns off (`{hash_key_not_null: false}`; the key is the column kind and the
test, spec D56). A Satellite's v1 view has none of its own: it repeats its v0
table, whose tests cover the same rows. Besides `unique` and `not_null` on the
hash keys, a Link's foreign hash keys get a `relationships` test on their
Hub's hash key, a Satellite's parent hash key one on its parent, and a
reference Satellite's reference keys one on the reference Hub's columns. The
template function `relationships_test(model, field, test_arguments)` writes
one; `output.test_arguments` places its `to` and `field`: `top_level`
(default; every dbt version reads it, dbt 1.10+ warns that it is deprecated)
or `nested` under `arguments:` (dbt 1.12+, earlier only with the flag
`require_generic_test_arguments_property`). Importing a dbt project suggests
the one its dbt version or flag expects.

**Column names and descriptions in the YAML.** The columns datavault4dbt adds
(load date, record source, load end date, snapshot date, is-current and
is-active flags, a record-tracking satellite's stage column) are named as the
project's datavault4dbt variables say (`datavault4dbt.ldts_alias`,
`rsrc_alias`, `ledts_alias`, `sdts_alias`, `is_current_col_alias`,
`is_active_alias`, `stg_alias`), else with datavault4dbt's defaults; templates
read them from `dv_columns` (spec D54). An entity's own alias wins. A PIT's
YAML lists the columns datavault4dbt's `pit` writes: `hk_<model>` and
`<load date>_<model>` per satellite model it reads, `type` with a PIT type and
the record source with a custom one. A model or column without a stored
description gets a generic one unless `output.default_descriptions` is off
(spec D55).

**Quoted payload names.** datavault4dbt's `sat_v0` writes its payload as
given on every warehouse but Snowflake; its other macros quote names
themselves. A standard Satellite's column with `payload_quoting`
(`brackets`, `double_quotes`, `backticks`) is written in those quotes there
(`- "[from]"`), through the `quote_identifier` filter, and only there (spec
D49). A payload column named like a reserved word without one is warned
about (`validate.satellite.payload_reserved_word`). A source column without a known type
(a dbt project imported without its catalog) gets no `data_type` in the
sources file.

**PITs.** A PIT lists its satellites' v0 models, or their v1 views with
`reads_satellite_v1` (a satellite without a v1 view keeps its v0 model).
TurboVault's PIT template writes datavault4dbt's `clean_up_pit` post-hook;
a PIT whose stored `config` has `post_hook: []` (imported from a dbt
project whose PIT has none) is generated without it (spec D52).

**Files a dbt project already has.** Generating into an existing dbt project
replaces its model files with TurboVault's. With `output.keep_unchanged_files`
a model file is kept where it builds what TurboVault generates in another
format: one call of the same datavault4dbt macro with the same parameters
(`yaml_metadata` resolved, the macro's defaults applied, the notations
datavault4dbt accepts for one value unified), the same `config()` arguments,
and no SQL of its own besides comments. The write stage renders both files
the way the dbt import does; a kept file is recorded with its checksum and
counted in `write.files_kept_unchanged` (spec D53).

> **Workspace copies of the templates.** A workspace copies the bundled
> templates into its database once, and those copies win. Migrations `0020`,
> `0027`, `0028`, `0029`, `0032`, `0035`, `0037` and `0039` replace unedited copies of earlier bundled versions
> with the current ones. An edited copy keeps its fixed `config()` block and `_v0`/`_v1`
> names: it works for models without stored settings, and generation reports
> `render.template_outdated` on a model whose stored settings or name it
> ignores. Compare it with the bundled file, or reset it with
> `python manage.py populate_templates --overwrite` (which discards the edits).

Validation rejects two models of one name (`validate.model.duplicate_name`,
compared case-insensitively; pre-stages count, being models of the dbt project,
but pre-stages may share a name: several stages may read one model)
and names or folders that would leave the project
(`validate.model.invalid_name`, `validate.model.invalid_folder`). Before
writing, generation also compares every file's path, case-insensitively as
dbt, Windows and macOS do: two files of one path, e.g. a model named and placed
like a sources file, fail with `write.path_collision`, and nothing is written.
A file that would land outside the output folder is refused
(`write.path_outside_output`).

### Optional profiles.yml

Set `generate_profiles_yml=True` and pass a `profiles` mapping to also
emit a `profiles.yml` at the project root (artifact kind `dbt_profiles`,
counted in the plan, included in the ZIP). The mapping is rendered
verbatim; the engine does not curate adapter fields — which fields an adapter
needs is up to the caller (Studio keeps a per-adapter catalog).

Like `global_vars`, these are `EngineRuntimeConfig` settings for embedded
callers only. A project's `config.yml` has no equivalent, so CLI generation
never writes a `profiles.yml`.

```python
EngineRuntimeConfig(
    profile_name="my_profile",
    generate_profiles_yml=True,
    profiles={
        "my_profile": {
            "target": "dev",
            "outputs": {
                "dev": {
                    "type": "postgres",
                    "host": "localhost",
                    "user": "{{ env_var('DBT_USER') }}",
                    "password": "{{ env_var('DBT_PASSWORD') }}",
                },
            },
        },
    },
)
```

Secrets must be `{{ env_var('...') }}` references, without a default value
or with an empty one (`{{ env_var('DBT_PASSWORD', '') }}`): dbt uses a
default whenever the variable is unset, so a non-empty default is a literal
secret too. A reference may be piped to `as_native`
(`{{ env_var('BQ_KEYFILE') | as_native }}`), which turns a JSON variable into
a mapping.

A key is a secret when it ends in `password`, `passphrase`, `secret`, `token`,
`private_key`, `access_key` or `api_key`, or is `pass` or `keyfile_json`
(case-insensitive). That covers adapter-specific names such as
`oauth_client_secret` (Snowflake), `aws_secret_access_key` /
`aws_session_token` (Athena) and `jwt_token` (Trino), while fields like
`token_uri` or `private_key_path` stay plain. BigQuery's `keyfile_json` may
also be given inline as a mapping; its own secret fields (`private_key`, …)
are then checked the same way.

A literal value for a secret key, at any depth of the mapping, fails the run
with `render.literal_secret_in_profile` before anything is written. A
`profiles` value that is not a mapping, or cannot be written as YAML, fails
with `render.invalid_profiles`.

Secrets are the only thing the engine checks. Whether the mapping is a usable
dbt profile — targets, outputs, the adapter's fields, a profile matching
`profile_name` — is the caller's concern, as is a manually written
`profiles.yml` (like Studio's manual `dbt_project.yml`). A caller can run its
mapping through `render_profiles_yml()` to apply the same secret rules.

---

## The GenerationReport

Every invocation of the pipeline returns a `GenerationReport`. The same
object is serialized into `engine_report` on the Studio's `Job` model
and into `GenerationRun.report` for CLI history.

Top-level fields:

| Field | Meaning |
|-------|---------|
| `generation_run_id` | UUID of the persisted `GenerationRun`. |
| `project_id` | The target project. |
| `output_type` | `dbt` \| `sqlmesh` \| `json` \| `dbml`. |
| `status` | `success` \| `partial_success` \| `validation_failed` \| `failed`. |
| `is_dry_run` | `true` if the write stage was skipped. |
| `options` | The full `GenerationOptions` used. |
| `plan` | Counts of artifacts per entity type. |
| `artifacts` | Every artifact produced. For dry-runs `path` is `None`. |
| `issues` | Every issue produced anywhere in the pipeline. |
| `timings_ms` | Per-stage durations. |

### Status semantics

- **`success`** — no error-severity issues; all artifacts written.
- **`partial_success`** — errors recorded but at least one artifact
  landed. The "lenient" outcome.
- **`validation_failed`** — errors recorded and nothing was written
  (strict mode at validate stage, dry-run with errors, or a selection
  that left the plan empty).
- **`failed`** — an unexpected runtime error.

### Artifacts

Each `GeneratedArtifact` carries:

```json
{
  "kind": "sql_model",
  "entity_type": "hub",
  "entity_name": "hub_customer",
  "path": "/abs/path/to/raw_vault/hub_customer.sql",
  "size_bytes": 412,
  "checksum": "a1b2c3...",
  "content": null
}
```

`kind` is one of `sql_model`, `yaml_schema`, `project_yml`,
`packages_yml`, `sources_yml`, `dbt_profiles`, `sqlmesh_model`,
`sqlmesh_config`, `zip`, `json_export`, or `dbml_export`. `content` is
populated only when `options.return_content=True`.

### Issues

Each issue carries:

```json
{
  "severity": "error" | "warning" | "info",
  "code": "validate.hub.missing_hashkey",
  "message": "Standard hub must have a hashkey defined",
  "stage": "validate",
  "location": {
    "entity_type": "hub",
    "entity_name": "hub_customer",
    "field": "hashkey"
  },
  "entity": {
    "type": "hub",
    "name": "hub_customer",
    "group": "sales"
  },
  "suggestion": "Set a hashkey naming pattern on the project or the hub."
}
```

Note that `location` here is **entity- and field-scoped**, not
file/sheet/row-scoped: the generation pipeline reads from the Django
ORM, not from a source file, so file coordinates would be misleading.

### Issue code taxonomy

Codes are stable, dot-separated, and documented in
[`codes.md`](https://github.com/ScalefreeCOM/turbovault-engine/blob/main/backend/engine/services/generation/codes.md).

```
build.project_load_failed             build.export_inconsistent

validate.source.no_schema             validate.source.no_tables
validate.stage.no_source_table        validate.stage.no_keys             validate.stage.derived_column_no_datatype
validate.stage.uses_load_column
validate.stage.duplicate_hashdiff     validate.reference_table.satellite_without_v1
validate.model.duplicate_name         validate.model.invalid_name        validate.model.invalid_folder
validate.hub.missing_hashkey          validate.hub.no_business_keys      validate.hub.no_source_tables
validate.link.missing_hashkey         validate.link.too_few_hubs         validate.link.no_sources
validate.link.nh_without_payload      validate.link.no_hashkey_input
validate.satellite.no_parent          validate.satellite.no_stage        validate.satellite.no_columns       validate.satellite.no_hashdiff
validate.satellite.payload_reserved_word
validate.pit.no_satellites            validate.pit.no_snapshot_logic     validate.pit.no_tracked_entity
validate.snapshot.no_name             validate.snapshot.no_start_date    validate.snapshot.no_logic_patterns
validate.name.invalid                 validate.name.case_collision       validate.name.source_needs_quoting
validate.name.reserved_word           validate.name.too_long             validate.name.invalid_source_name
validate.name.unusual_display_name    validate.name.non_ascii

plan.unsupported_output_type          plan.empty_project

render.template_not_found             render.template_render_failed      render.entity_skipped
render.template_outdated              render.prestage.maintained_in_dbt  render.unsafe_path

write.io_error                        write.path_collision               write.zip_failed
write.path_outside_output

internal.bug
```

The legacy alphanumeric codes (`HUB_001`, `LNK_001`, …) from the older
generation pipeline still surface through `Issue.location.field`
for backwards-compatible dashboards.

---

## Audit trail: GenerationRun

Every pipeline invocation — including dry-runs and failed runs — is
persisted as a `GenerationRun` row on the project, except a run its
progress callback [stopped](#stopping-a-run-from-the-callback). List recent
runs:

```bash
turbovault generation-history --project my_project
turbovault generation-history --project my_project --limit 50
turbovault generation-history --interactive            # pick the project
turbovault generation-history --project my_project --type dbt
```

Each row carries:

| Field | Meaning |
|-------|---------|
| `started_at` / `finished_at` | When the run began and ended. |
| `status` | Terminal status (same values as `GenerationReport.status`). |
| `is_dry_run` | Whether it was a dry-run. |
| `output_type` | `dbt` / `json` / `dbml`. |
| `output_path` | Destination the caller requested (empty for dry-runs). |
| `error_strategy` | The mode used. |
| `output_type` | `dbt` / `sqlmesh` / `json` / `dbml`. |
| `files_generated` | Total artifacts persisted. |
| `error_count` / `warning_count` | Quick severity totals. |
| `report` | Full serialized `GenerationReport` JSON for deep inspection. |

The Studio frontend can link directly from a finished generation `Job`
to its underlying `GenerationRun` for richer drill-down UX in the
forthcoming Generation overhaul.

---

## Live progress

The pipeline accepts an optional `progress` callback that fires
`ProgressEvent`s as it runs. Every stage emits `started` and `done`; the
render and write stages also emit one `in_progress` event per file, with
`current` (1-based) and `total`. The Studio's Celery task forwards each
event's `message` into `Job.current_step` so polling clients see live
"Building project export" / "Validating model" / "Rendering dbt" /
"Writing files" / … updates, and turns the events into a run's detailed
log and progress bars.

```python
def on_progress(event: ProgressEvent) -> None:
    print(f"[{event.stage}] {event.status}: {event.message}", event.detail or "")

generate(project=p, output_type="dbt", progress=on_progress)
```

For the bundled TPC-H sample this prints, among others:

```
[build] started: Building project export
[build] done: Build complete {'entities': {'source': 1, 'source_table': 8, 'prestage': 0, 'stage': 8, 'hub': 10, 'link': 6, 'satellite': 12, 'pit': 1, 'reference_table': 1, 'snapshot_control': 1}}
...
[render] in_progress: Rendered models/30_raw_vault/customers/CUSTOMER_H.sql {'path': 'models/30_raw_vault/customers/CUSTOMER_H.sql', 'kind': 'sql_model', 'entity_type': 'hub_standard', 'entity_name': 'CUSTOMER_H'}
...
[write] done: Write complete {'files': 109, 'size_bytes': 61399}
[report] done: Generation success
```

### Event details

`ProgressEvent.detail` holds small JSON values (strings, numbers, booleans,
`None`, and lists and dicts of those). `message` is a short sentence for
people; read `detail` in code.

| Stage | Status | `detail` |
|-------|--------|----------|
| `build` | `done` | `{"entities": {<entity_type>: count}}`: what the export holds. Every key is present: `source` (source systems), `source_table`, `prestage`, `stage`, `hub`, `link`, `satellite`, `pit`, `reference_table`, `snapshot_control`. |
| `validate` | `done` | `{"errors": n, "warnings": n}`: the issues the validate stage found. |
| `plan` | `done` | `{"files_planned": n, "by_entity_type": {...}}`: the `GenerationPlan` fields. |
| `render` | `in_progress` | One per artifact rendered: `{"path", "kind", "entity_type", "entity_name"}`, as on `GeneratedArtifact`. `path` is relative to the output folder; a field is `None` where unknown (a JSON or DBML export has no path). |
| `render` | `done` | `{"files": n}`: the artifacts rendered. |
| `write` | `in_progress` | One per file written (none on a dry run): `{"path", "size_bytes"}`, `path` relative to the output folder (a JSON or DBML export: its file name). |
| `write` | `done` | `{"files": n, "size_bytes": total}`: the files written and their bytes, not counting the ZIP. `{"files": 0, "size_bytes": 0}` on a dry run. |

The other events carry no `detail`, and only `in_progress` events carry
`current` and `total`. Messages read "Rendered `<path>`" and "Wrote `<path>`".

- **Render** events follow once the renderer has produced the artifacts:
  the dbt and SQLMesh renderers build the whole project before handing any
  file over. `total` is the number of artifacts rendered, which can differ
  from the plan's `files_planned`, an estimate.
- **Write** events follow each file as it lands. A write-once file that
  already exists (SQLMesh's `config.yaml`, `config.json`,
  `requirements.txt`) is kept, not written, and doesn't count. A file that
  can't be written is an error issue and gets no event, so `current` then
  stops short of `total`.
- **Without a callback** nothing is built for it: the CLI and other callers
  pay nothing.

### Stopping a run from the callback

An `Exception` raised by the callback is ignored: a broken progress consumer
never fails a run. Any other `BaseException` (the Studio raises one to stop a
run at a safe point, and `KeyboardInterrupt` is one too) propagates out of
`generate()` unchanged. The run then has no report and no `GenerationRun`
row, and the files the write stage wrote before the stop stay on disk.

---

## Cookbook

### Generate a full dbt project to the conventional location

```bash
turbovault generate --project my_project --type dbt --zip
```

Outputs `<workspace>/projects/my_project/exports/dbt_project/` plus a
sibling `dbt_project.zip`.

### Preview what a run would do without writing anything

```bash
turbovault generate --project my_project --type dbt --dry-run
```

A `GenerationRun` row is still written so you can revisit the dry-run
plan in `turbovault generation-history`.

### Generate only the sales group's models

```bash
turbovault generate --project my_project --type dbt \
    --include-group sales
```

### Generate the SQL+YAML for one hub (e.g. CI verification of one change)

```bash
turbovault generate --project my_project --type dbt \
    --only hub:hub_customer
```

### Generate a SQLMesh project (DuckDB, default settings)

```bash
turbovault generate --project my_project --type sqlmesh
```

Outputs `<workspace>/projects/my_project/exports/sqlmesh/`. Run with:

```bash
cd <workspace>/projects/my_project/exports/sqlmesh
pip install -r requirements.txt
sqlmesh plan
```

### Generate a SQLMesh project for Snowflake

Configure the dialect in your project `config.yml`:

```yaml
output:
  sqlmesh:
    dialect: snowflake
    gateway: prod
```

Then generate:

```bash
turbovault generate --project my_project --type sqlmesh
```

### CI gate: fail the build on any model-level issue

```bash
turbovault generate --project my_project --type dbt \
    --mode strict --dry-run
```

Exits with code `0` only when the project is fully valid and renderable.
Code `2` if validation or render uncovers errors.

---

## Exit codes (CLI)

| Code | Meaning |
|------|---------|
| `0` | `success` |
| `1` | `partial_success` — some entities skipped, others written |
| `2` | `validation_failed` or `failed` — nothing was written |

These map cleanly to typical CI conventions: `0` = OK, `1` = OK with
warnings to triage, `2` = block.
