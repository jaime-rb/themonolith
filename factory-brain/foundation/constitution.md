# Constitution

The factory exists to build software with agents without losing the two things
that make software trustworthy: a reason for every decision, and a way to tell
whether it still holds.

## Articles

1. **Shared knowledge is reviewed.** Nothing becomes Factory Brain knowledge by
   being generated. It becomes knowledge by being proposed, read and accepted.
2. **A project owns its own brain.** The shared Brain is context, not a place to
   dump one project's notes. A decision that only concerns Cambridge stays in
   Cambridge.
3. **Every entry says where it came from.** An entry without provenance is a
   guess, and a guess must not be promoted.
4. **The mechanism follows the contract.** Runtimes, providers and templates are
   interchangeable; the contracts in `factory/` are not.
5. **Secrets never enter the Brain.** Not in a manifest, not in a decision, not
   in an example. They live in the environment of the deployment.
6. **Change is recorded.** A project may evolve past its template; what it may
   not do is evolve silently.

## What this forbids

- A project writing into `factory-brain/` directly.
- A workflow step named after a framework rather than an action.
- Promoting a learning without the approval the governance config requires.
