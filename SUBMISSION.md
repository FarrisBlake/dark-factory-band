# Dark Factory Hackathon — submission pack & runbook

Official page: https://starfieldlabs.ai/ai-hackathons/dark-factory-hackathon
(checked 2026-12-12). Luma mirror: https://luma.com/4fw5le2e

## Official rules (verified on the official page)

- **Prizes $3,500**: BAND top-3 overall $750/$500/$250; Starfield best
  small-model builds $1,000/$600/$400. Participation certificate on submit.
  Prize payout may take up to 90 days. Submissions original + MIT-compliant.
- **Eligibility**: anyone 18+, worldwide, fully online, free; teams 1–6;
  Starfield/BAND staff may join but can't win. BAND free tier, no card.
- **Required tech**: BAND with **at least 3 coding-agent seats working
  together in BAND Desktop** (macOS/Windows/Linux). Seats may share a
  runtime/model; a seat may be built on the BAND SDK and run on your
  machine/cloud/CI. All models allowed; open-weight focus; API or local.
- **The task is secret**, revealed ~2 days before kick-off (so ~Dec 12),
  same for every team; exact stages/tests/weights at kick-off.
  **Designing the band before kick-off is explicitly allowed; the run you
  submit starts at kick-off. No human steering during the run.**
- **Dates**: kick-off Mon 14 Dec 2026 17:00 UTC (= Dec 15 01:00 Beijing);
  registration + submissions close Mon 21 Dec 17:00 UTC
  (= **Dec 22 01:00 Beijing**), editing locks then.
- **Scoring**: stages passed (tests), app quality, agent collaboration.
- **What to submit**:
  1. 3+ seats in BAND Desktop, each with its own **generic** mandate file
     (no endpoint paths/field names/error codes/task detail — task detail
     goes in the job pasted into the room).
  2. One **public GitHub repo** clonable without a BAND account, containing
     seat mandates, `FACTORY.md`, and the **export of the BAND Desktop
     room**. Never commit API keys; env vars only.
  3. **Video ≤ 5 minutes** including a **recording of the BAND Desktop
     room that produced the solution** + walkthrough.
  4. **Service must build/run from a clean container with no outbound
     network**; doesn't start = zero.
  5. Submission form fields: **team name, project name, project
     description, PDF presentation, demo video (YouTube link or upload),
     public GitHub repo**.
- **Disqualifiers**: task-specific mandate; video without the room
  recording; service that doesn't start from a clean container.

## Status at 2026-12-12 (pre-kickoff prep done)

- [x] Generic mandates: `mandates/planner.md`, `builder.md`, `checker.md`
- [x] `FACTORY.md`, `README.md`, MIT `LICENSE`
- [x] Local pipeline `factory.py` (same mandates/handoffs, repair round,
      tests + smoke test, JSONL handoff log) — rehearsal run in `runs/`,
      produced service in `service/` (app + tests + Dockerfile)
- [x] BAND SDK seats `band_seats.py` + `requirements-band.txt`
      (`band-sdk[langgraph]==9.1.0`, per official tutorial) +
      `agent_config.example.yaml` (real config gitignored)
- [x] `presentation.pdf` (5 pages) for the submission form
- [x] `demo-rehearsal.mp4` rehearsal walkthrough (≤5 min, captioned) —
      **not** the final video; final must include the BAND room recording
- [ ] BAND account + BAND Desktop install + 3 seats + room (needs browser)
- [ ] Starfield Labs registration (needs browser)
- [ ] Public GitHub repo push (`gh` not logged in on this VM)
- [ ] Official task brief (revealed ~Dec 12; check email/site after
      registering) → final run after kick-off Dec 15 01:00 Beijing
- [ ] Room export into repo, final video with room recording, form submit

## Submission form copy (ready to paste)

- Team name: `Farris Blake` (solo)
- Project name: `Dark Factory — Planner/Builder/Checker on BAND`
- Project description:
  > A dark factory of three coding-agent seats in BAND Desktop — planner,
  > builder and checker — each with a fully generic mandate. The driver
  > posts one job brief; the planner turns it into stages with observable
  > done-criteria, the builder implements it with tests and a Dockerfile,
  > and the checker verifies every criterion by running the tests and
  > smoke-testing the service before issuing a PASS/FAIL verdict, with a
  > repair round on failure. No human steering between brief and verdict.
  > Open-weight models via a free API tier; the service runs from a clean
  > container with no outbound network; secrets come from environment
  > variables only. The same mandates also run locally via factory.py,
  > which produced the rehearsal service and handoff log in the repo.
- PDF presentation: `presentation.pdf`
- Demo video: final cut (room recording + walkthrough, ≤5 min) — upload or
  YouTube link
- GitHub repo: public repo URL (after push)

Registrant facts (truthful, minimal): Farris Blake, Guangzhou Software
College, graduating 2028, farrisblake521@gmail.com. No address/phone.

## Exact steps for the parent agent (cloud browser, Environment 2)

1. **Starfield registration**: open
   https://starfieldlabs.ai/ai-hackathons/dark-factory-hackathon → Register
   → sign in with Google `farrisblake521@gmail.com` (or email link) →
   answer the quick questions truthfully (solo, student, Guangzhou
   Software College, 2028) → accept event rules. Then check that mailbox
   for the task-reveal email (~Dec 12) and save the brief verbatim.
2. **BAND account**: https://app.band.ai → create free account (same
   Google/email; no card). In the dashboard: **Connect Remote Agent** ×4,
   names exactly `Planner Agent`, `Builder Agent`, `Checker Agent`,
   `Driver Agent`, description ≥10 chars each; copy each agent ID + API
   key (shown once) into `agent_config.yaml` locally (never commit).
   **New room**, add all four agents, copy room ID from the URL.
3. **BAND Desktop**: download from https://docs.band.ai/band-desktop/install
   (Linux: both `.deb` files; or Windows installer on the user's PC if he
   prefers). Sign in via "Connect to Band", enable a coding-agent runtime
   (OpenCode / Gemini CLI / ACP) or rely on the SDK seats; confirm the
   room and seats are visible on the live board. **This GUI is where the
   mandatory room recording must be captured during the final run.**
4. **GitHub**: log in as the chosen account (parent/user to confirm
   FarrisBlake vs 4orky), create **public** repo `dark-factory-band`,
   push this directory. Verify a logged-out clone works.
5. **Final run (after Dec 15 01:00 Beijing)**: start the three seats
   (`band_seats.py planner|builder|checker` with model env vars, or the
   Desktop seats), screen-record the BAND Desktop room, paste the
   official task brief as the driver mentioning the planner, do not
   steer. Export the room into `room-export/`, put the produced service
   in `service/`, verify `docker build` + run with `--network none`,
   cut the ≤5-min video (room recording + walkthrough), push, then fill
   the Starfield submission form with the copy above before
   **Dec 22 01:00 Beijing**.

## Risks / honest notes

- Without the BAND Desktop room recording + room export the entry is
  disqualified — the rehearsal video/log alone cannot be submitted.
- Free-tier model endpoints drop connections on long outputs (observed
  2026-12-12); `factory.py` retries 3×. For the final run, a steadier
  open-weight API key (free tier) is worth wiring via env vars.
- Docker is not installed on this VM, so the container build itself is
  unverified here; the service is stdlib-only and smoke-tested directly.
  Verify `docker build/run --network none` wherever Docker exists before
  submitting.
