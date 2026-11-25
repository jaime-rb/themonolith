"""`factory` command line.

The CLI is deliberately thin: it parses arguments, resolves the factory root and
prints a report. Every decision lives in a module that a test can call directly,
so the same code is exercised with and without a terminal.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from factory.core.config import FactorySettings
from factory.core.exceptions import FactoryError
from factory.provisioner.provisioner import ProjectProvisioner

EXIT_OK = 0
EXIT_ERROR = 1


def _factory_root(explicit: str | None) -> Path:
    """Where the factory lives: `--root`, then `FACTORY_ROOT`, then the cwd."""

    if explicit:
        return Path(explicit).expanduser().resolve()
    from_env = os.environ.get("FACTORY_ROOT")
    if from_env:
        return Path(from_env).expanduser().resolve()
    return Path.cwd()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="factory",
        description="AI Factory: create and operate projects from versioned templates.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Factory root (default: $FACTORY_ROOT or the current directory).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create", help="Create a project from a template.")
    create.add_argument("--id", required=True, help="Project id, e.g. crm-platform.")
    create.add_argument("--name", required=True, help="Human-readable name.")
    create.add_argument("--description", default="", help="One line about the project.")
    create.add_argument(
        "--template",
        default=None,
        help="Template id (default: the one in factory.yaml).",
    )
    create.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be created without writing anything.",
    )
    create.add_argument(
        "--json",
        action="store_true",
        help="Print the report as JSON, for scripts.",
    )

    listing = subparsers.add_parser("list", help="List registered projects.")
    listing.add_argument("--json", action="store_true", help="Print JSON.")

    deploy = subparsers.add_parser(
        "deploy", help="Deploy a project with the mechanism its manifest declares."
    )
    deploy.add_argument("--id", required=True, help="Project id to deploy.")
    deploy.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve and print the deployment plan without running it.",
    )

    validate = subparsers.add_parser(
        "validate", help="Validate factory configuration, schemas and manifests."
    )
    validate.add_argument("--json", action="store_true", help="Print JSON.")

    return parser


def _settings(args: argparse.Namespace) -> FactorySettings:
    return FactorySettings.from_root(_factory_root(args.root))


def _cmd_create(args: argparse.Namespace) -> int:
    provisioner = ProjectProvisioner(_settings(args))
    report = provisioner.create(
        project_id=args.id,
        name=args.name,
        description=args.description,
        template_id=args.template,
        dry_run=args.dry_run,
    )
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
        return EXIT_OK

    verb = "Would create" if report.dry_run else "Created"
    print(f"{verb} {report.project_id} from template {report.template_id} "
          f"{report.template_version}")
    print(f"  {report.project_dir}")
    print(f"  {len(report.files)} files")
    if report.registered:
        print("  registered in registry.yaml")
    elif report.dry_run:
        print("  (dry run: nothing written, nothing registered)")
    return EXIT_OK


def _cmd_list(args: argparse.Namespace) -> int:
    provisioner = ProjectProvisioner(_settings(args))
    rows = provisioner.list_projects()
    if args.json:
        print(json.dumps(rows, indent=2))
        return EXIT_OK

    if not rows:
        print("No projects registered yet. Create one with `factory create`.")
        return EXIT_OK

    width = max(len(row["id"]) for row in rows)
    print(f"{'ID'.ljust(width)}  {'STATUS':<13}  {'TEMPLATE':<18}  PRESENT")
    for row in rows:
        template = f"{row['template']} {row['template_version']}".strip()
        present = "yes" if row["present"] else "MISSING"
        print(f"{row['id'].ljust(width)}  {row['status']:<13}  {template:<18}  {present}")
    return EXIT_OK


def _cmd_deploy(args: argparse.Namespace) -> int:
    # Imported here so `factory create` never pays for the deployment module.
    from factory.deploy import deploy_project

    settings = _settings(args)
    plan = deploy_project(settings, project_id=args.id, dry_run=args.dry_run)
    if args.dry_run:
        print(json.dumps(plan, indent=2))
    else:
        print(f"Deployed {args.id}: {plan.get('summary', 'done')}")
    return EXIT_OK


def _cmd_validate(args: argparse.Namespace) -> int:
    from factory.validate import validate_factory

    settings = _settings(args)
    report = validate_factory(settings)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for check in report["checks"]:
            mark = "ok  " if check["ok"] else "FAIL"
            print(f"[{mark}] {check['name']}: {check['detail']}")
    return EXIT_OK if report["ok"] else EXIT_ERROR


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)

    handlers = {
        "create": _cmd_create,
        "list": _cmd_list,
        "deploy": _cmd_deploy,
        "validate": _cmd_validate,
    }
    try:
        return handlers[args.command](args)
    except FactoryError as exc:
        # An operator mistake, reported as such: no traceback, no code 2.
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
