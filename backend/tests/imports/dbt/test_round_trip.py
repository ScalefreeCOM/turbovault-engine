"""Round trip: a generated dbt project, parsed by dbt and imported, generates
the same files again (spec §12).

The TPC-H sample is generated, dbt parses the result (``dbt parse`` writes
``target/manifest.json`` without connecting to a database), the manifest is
imported into a new project with the settings it suggests, and that project
is generated again. Both dbt projects must match file by file.

Opt-in, as it needs dbt:

- ``TURBOVAULT_DBT``: a dbt executable with an adapter (e.g. a virtualenv with
  dbt-core and dbt-postgres; it can be another one than the Engine's);
- ``TURBOVAULT_DATAVAULT4DBT`` (optional): a local datavault4dbt package
  folder; without it ``dbt deps`` downloads the package;
- ``TURBOVAULT_DBT_PROFILES_DIR`` (optional): a profiles folder with a
  ``default`` profile; without it a placeholder Postgres profile is used.
"""

from __future__ import annotations

import difflib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

DBT = os.environ.get("TURBOVAULT_DBT")
DATAVAULT4DBT = os.environ.get("TURBOVAULT_DATAVAULT4DBT")
TPCH = Path(__file__).resolve().parents[4] / "TurboVault_TPCH_Data.db"

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(
        not DBT, reason="set TURBOVAULT_DBT to a dbt executable to run the round trip"
    ),
]

# dbt parse reads the profile but doesn't connect.
PLACEHOLDER_PROFILE = """{name}:
  target: parse
  outputs:
    parse:
      type: postgres
      host: localhost
      port: 5432
      user: parse_only
      password: "{{{{ env_var('TURBOVAULT_UNUSED_PASSWORD', 'unused') }}}}"
      dbname: parse_only
      schema: public
      threads: 1
"""

# The sample's own name clash: two Links share the hash key name
# HK_nation_test_link_l (validate.stage.duplicate_hashkey). The nation stage
# computes it for one of them, and the other comes back with its columns.
# (Two Hubs share the hash key HK_NATION_REGION_H: the relationships test
# TurboVault writes on a Link's column tells the import which one it means.)
KNOWN_DIFFERENCES = {
    "models/30_raw_vault/region/nation_test_link.sql",
    "models/30_raw_vault/region/nation_test_link.yml",
}


def profiles_dir(tmp_path: Path, profile: str = "default") -> Path:
    """TURBOVAULT_DBT_PROFILES_DIR, else a folder with a placeholder profile."""
    if os.environ.get("TURBOVAULT_DBT_PROFILES_DIR"):
        return Path(os.environ["TURBOVAULT_DBT_PROFILES_DIR"])
    folder = tmp_path / "profiles"
    folder.mkdir(exist_ok=True)
    (folder / "profiles.yml").write_text(
        PLACEHOLDER_PROFILE.format(name=profile), encoding="utf-8"
    )
    return folder


def dbt_parse(project: Path, profiles: Path) -> None:
    """Install the project's packages and parse it (in place)."""
    if DATAVAULT4DBT:
        # Install the local package, then put the project's packages.yml back
        original = (project / "packages.yml").read_text(encoding="utf-8")
        (project / "packages.yml").write_text(
            f"packages:\n  - local: {DATAVAULT4DBT}\n", encoding="utf-8"
        )
        _dbt("deps", cwd=project, profiles=profiles)
        (project / "packages.yml").write_text(original, encoding="utf-8")
        (project / "package-lock.yml").unlink(missing_ok=True)
    else:
        _dbt("deps", cwd=project, profiles=profiles)
    _dbt("parse", cwd=project, profiles=profiles)


def _dbt(*args: str, cwd: Path, profiles: Path) -> None:
    result = subprocess.run(
        [str(DBT), *args, "--profiles-dir", str(profiles)],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (
        result.returncode == 0
    ), f"dbt {' '.join(args)} failed:\n{result.stdout[-4000:]}\n{result.stderr[-2000:]}"


def _parse(generated: Path, work: Path, profiles: Path) -> Path:
    """A copy of the generated project, parsed by dbt."""
    shutil.copytree(generated, work)
    dbt_parse(work, profiles)
    return work


def _files(root: Path) -> dict[str, str]:
    """The generated files (without TurboVault's record of them)."""
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in root.rglob("*")
        if path.is_file() and ".turbovault" not in path.relative_to(root).parts
    }


def test_a_generated_project_comes_back_as_it_was(django_setup, tmp_path):
    from engine.models import Project
    from engine.services.generation import generate
    from engine.services.imports import (
        DbtSource,
        ImportOptions,
        SqliteSource,
        import_metadata,
    )
    from engine.services.runtime_config import (
        EngineRuntimeConfig,
        resolve_runtime_config,
    )

    profiles = profiles_dir(tmp_path)

    original = Project.objects.create(name="tpch")
    report = import_metadata(
        project=original, source=SqliteSource(path=TPCH), options=ImportOptions()
    )
    assert report.status in ("success", "partial_success"), report.issues
    first = tmp_path / "first"
    result = generate(project=original, output_type="dbt", output_path=first)
    assert result.status == "success", result.issues
    parsed = _parse(first, tmp_path / "parsed", profiles)

    # Imported like the CLI does: a dry run, its suggestions, the import
    copy = Project.objects.create(name="tpch_copy")
    config = EngineRuntimeConfig(project_name="tpch_copy", dbt_project_name="tpch_copy")
    preview = import_metadata(
        project=copy,
        source=DbtSource(path=parsed),
        options=ImportOptions(dry_run=True),
        runtime_config=config,
    )
    config = config.with_settings(
        {key: s.value for key, s in preview.project_settings.suggestions.items()}
    )
    report = import_metadata(
        project=copy,
        source=DbtSource(path=parsed),
        options=ImportOptions(),
        runtime_config=config,
    )
    errors = {(i.code, i.message.split(":")[0]) for i in report.issues}
    assert not {e for e in errors if e[0].startswith("dbt.link")}
    assert not [i for i in report.issues if i.severity == "error"]
    second = tmp_path / "second"
    result = generate(
        project=copy, output_type="dbt", output_path=second, runtime_config=config
    )
    assert result.status == "success", result.issues

    # The import suggests what the parsing dbt reads (spec D48): from dbt 1.12
    # on, a generic test's arguments under ``arguments:``
    expected = first
    if config.test_arguments != "top_level":
        expected = tmp_path / "expected"
        result = generate(
            project=original,
            output_type="dbt",
            output_path=expected,
            runtime_config=resolve_runtime_config(original, None).with_settings(
                {"test_arguments": config.test_arguments}
            ),
        )
        assert result.status == "success", result.issues

    before, after = _files(expected), _files(second)
    differing = {
        name
        for name in before.keys() | after.keys()
        if before.get(name) != after.get(name)
    }
    unexpected = sorted(differing - KNOWN_DIFFERENCES)
    _generate_back_into(copy, parsed, config, profiles)
    assert not unexpected, "\n".join(
        line
        for name in unexpected[:5]
        for line in difflib.unified_diff(
            (before.get(name) or "").splitlines(),
            (after.get(name) or "").splitlines(),
            f"first/{name}",
            f"second/{name}",
            lineterm="",
        )
    )


def _generate_back_into(project, dbt_project: Path, config, profiles: Path) -> None:
    """The way back (spec D17): the imported project generated into the dbt
    project it came from, which keeps its dbt_project.yml, and still parses."""
    from engine.services.generation import generate

    shutil.rmtree(dbt_project / ".turbovault")  # a dbt project of its own
    own = "# The project's own comment\n" + (dbt_project / "dbt_project.yml").read_text(
        encoding="utf-8"
    )
    (dbt_project / "dbt_project.yml").write_text(own, encoding="utf-8")

    result = generate(
        project=project,
        output_type="dbt",
        output_path=dbt_project,
        runtime_config=config,
    )

    codes = {issue.code for issue in result.issues}
    assert "render.project_files_kept" in codes
    assert "write.model_defined_twice" not in codes
    assert (dbt_project / "dbt_project.yml").read_text(encoding="utf-8") == own
    _dbt("parse", cwd=dbt_project, profiles=profiles)


def test_dbt_reads_the_sources_as_the_project_declared_them(django_setup, tmp_path):
    """The sources TurboVault writes from what it imported (spec D48): dbt
    finds the same warehouse tables, freshness, queries and tests."""
    import json

    import yaml
    from engine.models import Project
    from engine.services.generation import generate
    from engine.services.generation.types import GenerationOptions

    from tests.imports.dbt.test_dbt_mapping import import_shop, shop
    from tests.imports.dbt.test_project_files import (
        LOADED_QUERY,
        PAYMENTS,
        WEBSHOP_CARTS,
        WEBSHOP_CUSTOMERS,
        _source_test,
    )

    tests = [
        _source_test(
            "accepted_values",
            "Webshop",
            "customers",
            column="EMAIL",
            arguments={"values": ["a@example.com"]},
            config={"severity": "warn"},
        ),
        _source_test("unique", "Webshop", "carts", column="CART_ID"),
    ]
    path = shop(tmp_path, *tests, sources=(WEBSHOP_CUSTOMERS, WEBSHOP_CARTS, PAYMENTS))
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["metadata"]["dbt_version"] = "1.12.0"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    project = Project.objects.create(name="webshop")
    assert import_shop(project, path).status == "success"
    generated = tmp_path / "generated"
    report = generate(
        project=project,
        output_type="dbt",
        output_path=generated,
        options=GenerationOptions(),
    )
    assert report.status == "success", report.issues
    profile = yaml.safe_load((generated / "dbt_project.yml").read_text())["profile"]

    parsed = _parse(generated, tmp_path / "parsed", profiles_dir(tmp_path, profile))

    result = json.loads((parsed / "target" / "manifest.json").read_text())
    sources = {
        (node["source_name"], node["name"]): node for node in result["sources"].values()
    }
    customers = sources[("Webshop", "customers")]
    assert customers["identifier"] == "WS_CUSTOMERS_V2"
    assert customers["freshness"]["warn_after"] == {"count": 12, "period": "hour"}
    assert customers["loaded_at_query"] == LOADED_QUERY
    assert customers["meta"] == {"owner": "web team", "pii": True}
    assert sources[("payments", "transfers")]["tags"] == ["finance"]
    found = {
        node["test_metadata"]["name"]: node
        for node in result["nodes"].values()
        if node["resource_type"] == "test" and node.get("test_metadata")
    }
    accepted = found["accepted_values"]
    assert accepted["test_metadata"]["kwargs"]["values"] == ["a@example.com"]
    assert accepted["column_name"] == "EMAIL"
    assert accepted["config"]["severity"].lower() == "warn"
    # A table's test naming a column the table doesn't list
    assert found["unique"]["test_metadata"]["kwargs"]["column_name"] == "CART_ID"
