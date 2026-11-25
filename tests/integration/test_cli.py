"""The CLI, end to end, through `main()`.

These tests call the same entry point a terminal does, because a CLI that parses
arguments differently from the function it calls is a defect the unit tests
cannot see.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory.provisioner.cli import EXIT_ERROR, EXIT_OK, main


def _run(root: Path, *args: str) -> int:
    return main(["--root", str(root), *args])


def test_create_then_list(factory_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(factory_root, "create", "--id", "demo-one", "--name", "Demo One") == EXIT_OK
    capsys.readouterr()

    assert _run(factory_root, "list", "--json") == EXIT_OK
    rows = json.loads(capsys.readouterr().out)

    assert [row["id"] for row in rows] == ["demo-one"]


def test_create_reports_json(factory_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(
        factory_root, "create", "--id", "demo-one", "--name", "Demo One", "--json"
    ) == EXIT_OK

    report = json.loads(capsys.readouterr().out)

    assert report["project_id"] == "demo-one"
    assert report["registered"] is True


def test_a_bad_id_exits_with_an_error(factory_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(factory_root, "create", "--id", "Bad Id", "--name", "Bad") == EXIT_ERROR

    assert "Invalid project id" in capsys.readouterr().err


def test_validate_succeeds_on_a_clean_factory(factory_root: Path) -> None:
    assert _run(factory_root, "validate") == EXIT_OK


def test_validate_fails_when_a_registered_project_is_missing(
    factory_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(factory_root, "create", "--id", "demo-one", "--name", "Demo One") == EXIT_OK
    (factory_root / "projects" / "demo-one").rename(factory_root / "projects" / "elsewhere")
    capsys.readouterr()

    assert _run(factory_root, "validate") == EXIT_ERROR
    assert "missing directory" in capsys.readouterr().out


def test_deploy_dry_run_resolves_without_running(
    factory_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A project without a deploy manifest is an error, so one is generated."""

    assert _run(factory_root, "create", "--id", "demo-one", "--name", "Demo One") == EXIT_OK
    project = factory_root / "projects" / "demo-one"
    script = project / "deploy.sh"
    script.write_text("#!/usr/bin/env bash\necho deployed\n", encoding="utf-8")
    script.chmod(0o755)
    (project / ".factory" / "deploy.yaml").write_text(
        "deploy:\n  mechanism: script\n  script: deploy.sh\n  http_port: 9100\n",
        encoding="utf-8",
    )
    capsys.readouterr()

    assert _run(factory_root, "deploy", "--id", "demo-one", "--dry-run") == EXIT_OK
    plan = json.loads(capsys.readouterr().out)

    assert plan["settings"]["http_port"] == 9100
    assert plan["summary"] == "dry run: nothing executed"


def test_deploy_needs_a_manifest(factory_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(factory_root, "create", "--id", "demo-one", "--name", "Demo One") == EXIT_OK
    capsys.readouterr()

    assert _run(factory_root, "deploy", "--id", "demo-one", "--dry-run") == EXIT_ERROR
    assert "deploy.yaml is missing" in capsys.readouterr().err
