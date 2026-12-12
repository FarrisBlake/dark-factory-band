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
