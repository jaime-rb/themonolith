# Migrations for the operational memory

PostgreSQL is optional in v0.1.0. When a project enables the `database` extra and
the postgres memory provider, its schema lives here, versioned alongside the
platform rather than inside a project.

Nothing in this folder runs yet: the filesystem Brain is the active provider.
