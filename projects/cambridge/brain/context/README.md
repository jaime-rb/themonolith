# The project's Brain: what Cambridge knows about itself.
#
# The factory Brain is shared philosophy; this is the project's own memory. A
# decision that only concerns this trainer belongs here, not in the shared Brain.

## Context

A local-first trainer for Cambridge English (A2–C2) and Norskprøven (A1–C1). One
or more learners share a device; profiles are a convenience for keeping their
history apart, not authentication.

## Constraints

- The content is authored and validated, not generated on the fly for the
  learner to trust. Every objective answer is corrected deterministically.
- The deployment target is a Raspberry Pi on the home network, reachable at
  `http://192.168.1.151:8081`.
- The database is SQLite in a bind mount; the app runs a single worker for that
  reason.

## Where the detail lives

| Topic | Document |
| --- | --- |
| Architecture and engines | `docs/architecture.md` |
| Deployment and persistence | `docs/deployment.md` |
| Lessons and contrast items | `docs/lessons.md` |
| Vocabulary review | `docs/vocabulary.md` |
