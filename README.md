# Dark Factory — a 3-seat coding-agent factory on BAND

Planner → Builder → Checker: three coding agents that plan the work, build
it, check each other's results and hand over a finished app with no human
steering. Built for the **Dark Factory Hackathon** (Starfield Labs × BAND).

See [FACTORY.md](FACTORY.md) for the design and the generic seat mandates
in [`mandates/`](mandates/).

## Quick start (local rehearsal)

```bash
export LLM_BASE_URL=https://<openai-compatible-endpoint>/v1
export LLM_API_KEY=<your key>          # env only, never committed
export LLM_MODEL=<model name>
python3 factory.py --job job.example.txt --out service \
        --log runs/rehearsal.jsonl
```

The pipeline posts the job to the planner, hands the plan to the builder,
writes the service, runs its tests, smoke-tests it, repairs once on
failure, and prints the checker's verdict. Exit code 0 means PASS.

## Run the produced service

```bash
cd service
python3 -m unittest -v        # tests
PORT=8000 python3 app.py      # serve
# or, containerised (no outbound network needed):
docker build -t dark-factory-service .
docker run --rm -p 8000:8000 dark-factory-service
curl localhost:8000/health
```

## Run the seats in BAND

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r requirements-band.txt
cp agent_config.example.yaml agent_config.yaml   # fill in, stays gitignored
.venv/bin/python band_seats.py planner   # + builder, checker in parallel
```

Create the four agents (Planner/Builder/Checker/Driver) via
"Connect Remote Agent" at app.band.ai, put them in one room, and post the
job brief mentioning the planner. Watch the handoffs in BAND Desktop.

## Layout

- `mandates/` — the three generic seat mandates (the factory itself)
- `factory.py` — local pipeline running the same mandates/handoffs
- `band_seats.py` — the seats as BAND SDK agents
- `service/` — output of the latest rehearsal run (app, tests, Dockerfile)
- `stage-1/` — Exposure stage-1 service (app, own spec tests, Dockerfile, RUN.md)
- `JOB-BRIEF-stage1.md` — the single dispatch brief for the submitted run
- `VIDEO-SCRIPT.md` — ≤5 min video script + capture checklist
- `runs/` — JSON-lines handoff logs from rehearsal runs
- `room-export/` — export of the BAND Desktop room (added after the run)
- `demo-rehearsal.mp4` — rehearsal walkthrough (final video adds the
  BAND Desktop room recording)
- `presentation.pdf` — submission presentation

MIT licensed. No credentials in this repo; secrets come from the
environment only.
