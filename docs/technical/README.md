# Doxa — technical documentation package

This package describes the Doxa recruitment platform built for Training Camp XIII. It covers the
agentic AI service (`agentic/`) and the core backend (`backend/`) as they exist on branch
`integration-backend` on 2026-12-21.

| # | Document | For |
|---|---|---|
| 1 | [Project overview and functional specification](01-project-overview.md) | Everyone: what the system does and why |
| 2 | [Technical architecture and system design](02-technical-architecture.md) | Developers, architects |
| 3 | [Agentic AI architecture and workflows](03-agentic-architecture.md) | AI engineers, the jury |
| 4 | [Database design and documentation](04-database-design.md) | Developers, data reviewers |
| 5 | [Technical solutions and engineering decisions](05-engineering-decisions.md) | Reviewers, maintainers |
| 6 | [Testing, evaluation and future improvements](06-testing-and-roadmap.md) | Evaluators, the next team |

## How to read the status labels

Every feature claim in these documents carries one of these labels:

- **Implemented**: code exists and automated tests exercise it.
- **Partial**: code exists, but part of the path is mocked, optional, or waiting on another component.
- **Proposed**: designed or documented, but not built.

The `frontend/` folder of the repository is empty. The agentic service exposes the APIs, card schemas and
server-sent events a frontend would use, but no user interface exists yet. The diagrams therefore show
"Client (frontend or API caller)" rather than a real UI.

## Evidence sources

Claims point to source files with relative links. The database chapter was generated from the backend's
SQLAlchemy metadata (37 tables), not written by hand. The test figures come from runs made on 2026-12-21.
Each chapter says which figures were re-run for this package and which ones are reported by the team from
earlier runs.

Related documents already in the repository: [agentic-workflows.md](../agentic-workflows.md),
[backend-integration.md](../backend-integration.md), [decisions.md](../decisions.md),
[permissions.md](../permissions.md), [PRESENTATION_FACTS.md](../PRESENTATION_FACTS.md),
[agentic/CONTRACTS.md](../../agentic/CONTRACTS.md), [agentic/GUARDRAILS.md](../../agentic/GUARDRAILS.md).
