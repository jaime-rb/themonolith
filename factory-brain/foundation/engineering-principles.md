# Engineering principles

## Correctness before cleverness

A deterministic check beats a model's opinion every time. Objective answers are
graded by comparison, generated content is validated before it is shown, and a
model is never the thing that decides whether an answer is right.

This is not anti-AI; it is the only way an agent-built system can be trusted.
The model writes the candidate; the validator decides whether it ships.

## Small, named steps

A step has one verb, one owner and one output. "Analyse, design, implement,
review, test, capture" is a workflow a person can follow on paper. A step that
does three things cannot be retried, reviewed or replaced independently.

## Make the failure visible

An agent that fails returns a failed result, not an exception in the middle of a
workflow. A deployment that cannot migrate stops before starting the new
containers. A missing file raises at the point it is needed, with the path in the
message. Silence is the one failure mode that costs the most time later.

## Prefer one source of truth

A port number lives in one manifest, not in a script and a compose file and a
doc. When two places can disagree, one of them is a copy waiting to drift.

## Reproducible environments

Pinned dependencies, lockfiles and container images. A test that passes on one
machine and not another is a bug in the environment, and the fix belongs in the
manifest, not in a README.

## Delete rather than disable

Dead code, unused settings and abandoned flags are removed. A flag nobody reads
is indistinguishable from a feature nobody has, except it still costs reading
time and invites someone to trust it.
