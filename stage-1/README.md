# Exposure — stage 1

Backend tracking what each deployment runs, which advisories it is
exposed to, and the daily patch plan. Python 3.12 standard library
only; see `RUN.md` to build and start.

## Design

- **One in-memory state, journaled durability.** Every mutating
  request is appended to a journal file and fsynced before its
  response is sent; a snapshot compacts the journal past 4 MiB.
  Restart (including a kill) replays snapshot + journal, restoring
  state and idempotency records exactly. Cost per request is
  O(request), not O(state).
- **Check order is the spec's order:** token → permission → path ids
  → body validation → idempotency repeat → `stale_time` → state.
  Body validation runs before repeat recognition, so a reused key
  with an invalid body is a 422, and a retry of an accepted request
  returns its first response even after time has moved on.
- **Exposures are derived, never edited directly.** A scan or an
  advisory publication opens/closes exposures; `fix_by` is fixed at
  open time and never moves. Reopening after a close is a new
  exposure with a new `fix_by`.
- **Planner.** Candidates are (deployment, package) pairs. The
  version is chosen by net expected weight-days avoided over a
  3-day horizon — every exposure closed counts, every exposure the
  upgrade would create by landing inside another advisory's range
  counts against it (plus a further week). Expected weight folds in
  the exploited multiplier as a likelihood-weighted expectation and
  the overdue multiplier at switch-on. Ranking scales with days
  until the deployment's next maintenance window. Slots fill while
  any allowed upgrade closes an exposure. Tuned on an independent
  quarter simulation written from the spec: ~0.97x the starting
  policy's mean loss over 20 seeds.
- **Concurrency.** A single lock serialises requests; the listen
  backlog is sized for 50 in flight. At the spec's maximum volume
  (300 deployments, 100 advisories, 30,000 open exposures) a plan
  answers in under a second locally.

## Tests

`python3 -m unittest -v` — own tests written from the spec: auth and
check order, validation, exposure lifecycle, stale time and
idempotent retries (including refusals), token rotation, planning
windows and created-exposure avoidance, pagination, export/import,
and restart persistence after a kill.
