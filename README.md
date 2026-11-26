# AI Factory

**One Factory · One Shared Brain · Multiple Project Brains · Multiple Autonomous Agents.**

A monorepo for building and operating several software projects with agents,
without tying any of them to a specific agent framework, model provider or memory
technology.

The factory holds what every project should agree on — how to write code, what
"done" means, which standards apply. Each project holds what only it knows: its
context, its decisions, its learnings, and how it deploys. The first project here
is the **Cambridge English Trainer**, which pre-dates the factory and is
registered as `cambridge`.

## What exists in v0.1.0

| Piece | State |
| --- | --- |
| Monorepo layout, shared Brain, project registry | working |
| Four entity schemas + a deployment schema | working |
| `fullstack` project template, versioned | working |
| Project provisioner and `factory` CLI | working |
| Filesystem Brain with enforced project isolation | working |
| Agent contract and mock runtime | working |
| Sequential workflow engine | working |
| PostgreSQL / pgvector memory | scaffolded, inactive |
| Real agent runtimes (LangGraph, CrewAI) | open by design |

## Quick start

Requires Python 3.12+.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

factory validate        # is the factory coherent?
factory list            # every registered project
```

Create a project from the template:

```bash
factory create --id crm-platform --name "CRM Platform" \
  --description "Customer relationship management platform"

factory create --id shop --name "Shop" --dry-run   # plan only, writes nothing
```

Each command runs against the factory root: `--root`, then `$FACTORY_ROOT`, then
the current directory.

## Layout

```text
factory/                 the platform: config, provisioner, contracts
factory-brain/           shared knowledge, read by every project
project-templates/       versioned masters
projects/                generated and registered projects
  cambridge/             the trainer, with its own brain and deploy manifest
schemas/                 the interoperability contract
infrastructure/          optional services (Postgres + pgvector)
tests/                   the platform's own tests
```

A project contains `brain/`, `agents/`, `workflows/`, `.factory/` and its own
application code. The factory code is **not** copied into projects: they use the
central services through contracts.

## Deploying

A project owns its deployment, and declares it in `.factory/deploy.yaml`:

```yaml
deploy:
  mechanism: script        # script | docker-compose | none
  script: deploy.sh
  target: eniac@192.168.1.151
  http_port: 8081
```

```bash
factory deploy --id cambridge --dry-run   # resolve and print the plan
factory deploy --id cambridge             # run the declared mechanism
```

The manifest is the single source of the settings: the project's own `deploy.sh`
reads the same file, so the port lives in one place and the two can never
disagree.

## The seams

Everything that can be swapped sits behind a contract:

| Seam | Contract | Ships with |
| --- | --- | --- |
| Agent runtime | `factory/agents/contracts.py` | `mock` |
| Brain access | `factory/brain/contracts.py` | `filesystem` |
| Workflows | `factory/workflows/contracts.py` | sequential engine |
| Manifests | `schemas/*.schema.json` | five schemas |

Adding a runtime means adding an adapter to `factory/agents/runtime.py` and its
tests. Neither the projects nor the workflows change.

## Verifying

```bash
./scripts/validate.sh    # configuration, schemas, registry, manifests
./scripts/test.sh        # the platform, then each project's suite
```

## Working with Cambridge

Cambridge is an ordinary project in this monorepo:

```bash
cd projects/cambridge
make test            # 496 backend tests
make frontend        # Vite dev server
./deploy.sh          # the deployment its manifest declares
```

Its own documentation starts at `projects/cambridge/README.md` and
`projects/cambridge/docs/`.

## What is next

This is Foundation v0.1.0. The work that remains — a real agent runtime, workflow
approval gates, PostgreSQL memory and template migrations — is tracked in
[`docs/roadmap.md`](docs/roadmap.md), with the acceptance criteria for each and
the decisions that should not be re-litigated.

## Design notes

- **Isolation is enforced, not requested.** A project-scoped Brain read requires  the project id; the provider refuses without it, and never falls back to a
  shared folder.
- **Nothing generated becomes knowledge by being written.** Proposals go to a
  `proposals/` section that search does not read; promotion is a separate act.
- **A failed creation leaves no orphan.** Rendering happens in a temporary
  directory, and a registration failure removes the rendered project.
- **Templates are versioned and projects record theirs**, which is what makes a
  migration possible later.

The reasoning behind these is in `factory-brain/foundation/`.
