# {{PROJECT_NAME}}

{{PROJECT_DESCRIPTION}}

Generated from template `{{TEMPLATE_ID}}` `{{TEMPLATE_VERSION}}`.

## Layout

| Folder | What lives there |
| --- | --- |
| `.factory/` | Manifests: project identity, permissions, memory, deployment |
| `brain/` | This project's knowledge: context, decisions, learnings |
| `agents/` | The team definition and per-agent notes |
| `workflows/` | Processes, as data |
| `requirements/` | What the project must do |
| `architecture/` | How it does it |
| `backend/`, `frontend/` | The application |
| `tests/` | How it is verified |
| `quality/` | Review and quality gates |
| `infrastructure/` | Deployment plumbing |

## Working with the factory

```bash
factory validate          # check the whole factory is coherent
factory list              # every registered project
factory deploy --id {{PROJECT_ID}} --dry-run
```

The project owns its brain. Shared knowledge lives in the factory Brain and is
read, never written, from here.
