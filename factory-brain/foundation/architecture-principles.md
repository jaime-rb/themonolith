# Architecture principles

## One factory, one shared brain, many project brains

The factory holds what every project should agree on: how to write code, what
"done" means, which standards apply. A project holds what only it knows: its
context, its decisions, its learnings. The split is what lets ten projects share
a philosophy without sharing a codebase.

## Contracts at the seams

The places where parts meet are the places that change. So the seams are the
only thing defined up front:

| Seam | Contract |
| --- | --- |
| Agent runtime | `factory/agents/contracts.py` |
| Brain access | `factory/brain/contracts.py` |
| Workflows | `factory/workflows/contracts.py` |
| Manifests | `schemas/*.schema.json` |

Everything behind a seam can be replaced. A new runtime adapts to the contract;
it does not get a special case in the workflow engine.

## Isolation is enforced, not requested

A project reading knowledge asks for its own `project_id` explicitly, and the
provider refuses a project-scoped read without one. Semantic search, when it
arrives, must filter by scope and project before ranking — never after.

Convenience is not an argument for a default that leaks.

## Configuration is data

Deployment, technology choices and governance are declared in YAML and read by
code. A project's deploy mechanism is a value, not a branch in the factory. This
is what makes "each project deploys its own way" true without the factory
knowing the ways.

## Templates are versioned

A template has a version, and a project records the version it was created from.
That record is what makes a migration possible later: without it, "upgrade the
project to the new template" has no starting point.
