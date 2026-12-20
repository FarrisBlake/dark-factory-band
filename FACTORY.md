# FACTORY.md — how this dark factory works

Three coding-agent seats, one shared room, no human steering between the
job brief going in and the verdict coming out.

## Seats

| Seat | Mandate | Owns | Hands to |
|---|---|---|---|
| Planner | `mandates/planner.md` | Turning the brief into ordered stages with observable done-criteria | Builder |
| Builder | `mandates/builder.md` | Implementing the plan completely, with tests, container-ready | Checker |
| Checker | `mandates/checker.md` | Verifying every criterion with evidence; PASS/FAIL verdict | Planner + driver |

All three mandates are **generic**: they name no endpoints, field names,
error codes or anything tied to a specific task. Task detail lives only in
the job brief pasted into the room. Another team building something
completely different could use these mandates as they are.

## Handoff protocol

1. The driver posts one job brief, mentioning the planner.
2. Planner posts the plan, mentioning the builder.
3. Builder posts the finished files, mentioning the checker.
4. Checker runs the tests, smoke-tests the service, and posts PASS/FAIL
   mentioning the planner and the driver.
5. On FAIL, the defect list goes back to the builder for a repair round;
   the checker re-verifies. Nobody steers in between.

In BAND, a message wakes only the seats it @mentions, so the mentions are
the routing. `band_seats.py` implements each seat as a BAND SDK agent with
its own identity; the seats can equally run as BAND Desktop coding-agent
seats sharing a runtime and model.

## Two ways to run it

- **In BAND (the hackathon run):** create the four agents in the BAND web
  app, copy `agent_config.example.yaml` to `agent_config.yaml` (gitignored),
  install `requirements-band.txt`, start one `band_seats.py` process per
  seat, add all four to one room, and watch the room in BAND Desktop.
- **Locally (rehearsal / CI):** `factory.py` runs the identical mandates
  and handoff order in one process, writes the service to `--out`, runs
  its tests, smoke-tests `/health`, does one repair round on failure, and
  logs every handoff as JSON lines.

## Models and secrets

Any model works; the factory was rehearsed on open-weight models through a
free API tier. Model access is configured by environment variables only
(`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, or a local `ASK_PY` CLI).
No API keys or credentials are ever committed; `agent_config.yaml` and
`.env` are gitignored.

## The service contract

Whatever the builder produces must build and run from a clean container
with no outbound network: standard library only, port from the `PORT`
environment variable, tests included. A service that doesn't start scores
zero, so the checker smoke-tests startup before it can PASS.

## Reuse disclosure

Built for the Dark Factory Hackathon. The seat/handoff pattern follows the
official Starfield Labs three-agent-room tutorial; mandates, pipeline,
checker logic and rehearsal service are original to this repo. MIT licensed.

## Seats, harness and models (stage-1 run configuration)

| Seat | Harness | Model | Provider |
|---|---|---|---|
| Planner | OpenCode | `nvidia/nemotron-3-ultra-550b-a55b:free` | Kilo free gateway |
| Builder | OpenCode | `qwen3-coder-30b` | Synap free tier |
| Checker | OpenCode | `gemini-flash-lite-latest` | Google Gemini free tier |

Each mandate file starts with the same `Harness:` / `Model:` /
`Provider:` lines. If a seat's runtime changes before the submitted
run, its mandate line changes with it — the lines must name what the
seat actually ran. `harness usage` reads only Claude Code / Codex
logs, so for OpenCode seats the spend is reported here instead:
**total model spend $0** (free tiers only; wall-clock time of the
submitted run is read from the room log).

## Design choices and what they cost

- **Three seats, not more.** Planner/builder/checker is the smallest
  band where review is independent of implementation. More seats
  would split the work thinner without adding a distinct check.
- **Generic mandates, task in the brief.** The mandates describe how
  a seat works; everything task-specific is pasted into the room.
  Cost: the brief is long, and every handoff repeats it.
- **Free-tier open models.** Zero spend and no card anywhere. Cost:
  free endpoints drop long outputs and rate-limit; the pipeline
  retries, and a seat that cannot finish records a blocker instead
  of silently degrading.
- **Standard-library-only service.** The produced service builds and
  starts in a clean container with no downloads and no outbound
  network, so "doesn't start" failures are designed out. Cost: more
  hand-rolled HTTP/validation code than a framework would need.
- **State as one fsynced JSON document.** Every mutating response is
  durable before it is sent (atomic replace + fsync), so restarts —
  including a kill — cannot un-say a response. Cost: whole-state
  writes; fine at this data volume, wrong at 100x.

## How the factory catches bad work

- The checker re-derives every done-criterion from the brief and
  runs the tests itself; a builder claim without a test result is
  not a pass.
- The checker smoke-tests a clean start and probes boundary inputs
  (empty, invalid, duplicate, stale) the brief implies.
- A FAIL is a numbered defect list; the builder fixes exactly those
  items and hands back through the room, so review visibly changes
  the work and the trail stays in the room log and git history.
- If a seat cannot proceed, the coordinator records the blocker and
  evidence as the outcome rather than asking the human mid-run.

## Status (2026-12-15)

Stage 1 only, by the driver's decision. Prepared and verified
locally: generic mandates with harness/model lines, the stage-1
service with its own spec tests (16 passing) and a quarter
simulation of its planner against the spec's starting policy,
presentation draft, video script and the dispatch brief
(`JOB-BRIEF-stage1.md`). Still required for a ranked entry, and not
fabricated here: three BAND Desktop seats running the submitted
run in a fresh room, the downloaded `room.json`, a video containing
that room recording, and `usage.json`. Code prepared outside the
room is rehearsal material; the submitted stage-1 code must come
out of the room collaboration.

## Submitted run 2026-12-20
BAND SDK Remote Agent seats (not Desktop GUI), free model gemini-flash-lite-latest, spend $0. Room export room.json, replay video demo-room.mp4 generated from export.
